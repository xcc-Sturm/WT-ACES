param(
    [string]$AcesPath = 'D:\Program Files (x86)\WarThunder\win64\aces.exe',
    [string]$OutPath = (Join-Path (Split-Path $PSScriptRoot -Parent) 'docs\a1-binary-map-2.63.0.47.json')
)

$ErrorActionPreference = 'Stop'

$code = @'
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

public class SlotEntry {
    public int index;
    public string offset_hex;
    public string dx11_rva;
    public int dx11_size;
    public string dx12_rva;
    public string vulkan_rva;
    public int direct_text_refs;
    public List<string> strings;
}

public class FuncDump {
    public string name;
    public string rva;
    public string end_rva;
    public int size;
    public string prologue_hex;
    public string raw_hex;
    public List<string> calls;
    public List<string> rip_mem_refs;
    public List<string> strings;
}

public static class A1BinaryExtractor {
    static byte[] img;
    static uint textVA, textPtr, textSize;
    static uint rdataVA, rdataPtr, rdataSize;
    static uint dataVA, dataPtr, dataSize;
    static uint pdataPtr, pdataSize;
    static uint[] fnBegin, fnEnd;

    static int RvaToOff(uint rva) {
        if (rva >= textVA && rva < textVA + textSize) return (int)(textPtr + (rva - textVA));
        if (rva >= rdataVA && rva < rdataVA + rdataSize) return (int)(rdataPtr + (rva - rdataVA));
        if (rva >= dataVA && rva < dataVA + dataSize) return (int)(dataPtr + (rva - dataVA));
        return -1;
    }

    static Tuple<uint, uint> GetFn(uint rva) {
        int idx = Array.BinarySearch(fnBegin, rva);
        if (idx < 0) idx = ~idx - 1;
        if (idx >= 0 && rva < fnEnd[idx]) return Tuple.Create(fnBegin[idx], fnEnd[idx]);
        return Tuple.Create(0u, 0u);
    }

    static string ReadCString(uint rva) {
        if (rva < rdataVA || rva >= rdataVA + rdataSize) return null;
        int off = (int)(rdataPtr + (rva - rdataVA));
        int len = 0;
        while (len < 160 && off + len < img.Length && img[off + len] >= 32 && img[off + len] < 127) len++;
        if (len >= 2 && off + len < img.Length && img[off + len] == 0)
            return Encoding.ASCII.GetString(img, off, len);
        return null;
    }

    static string HexRange(uint rva, int len) {
        int off = RvaToOff(rva);
        if (off < 0 || off + len > img.Length) return "";
        var sb = new StringBuilder(len * 2);
        for (int i = 0; i < len; i++) sb.AppendFormat("{0:x2}", img[off + i]);
        return sb.ToString();
    }

    static List<string> CollectStringsInRange(uint fb, uint fe) {
        var list = new List<string>();
        var seen = new HashSet<string>();
        if (fb == 0 || fe <= fb) return list;
        int s = RvaToOff(fb);
        int e = RvaToOff(fe);
        if (s < 0 || e < 0) return list;
        for (int i = s; i < e - 7; i++) {
            byte b = img[i];
            if ((b == 0x8D || b == 0x8B) && (img[i + 1] & 0xC7) == 0x05) {
                uint cur = textVA + (uint)(i - textPtr);
                int d = BitConverter.ToInt32(img, i + 2);
                uint tr = (uint)((long)(cur + 6) + d);
                string str = ReadCString(tr);
                if (str != null && seen.Add(str)) list.Add(str);
            }
        }
        return list;
    }

    static Dictionary<int, uint> ParseFillTable(uint fnRva, out uint defaultStubRva) {
        defaultStubRva = 0;
        var fn = GetFn(fnRva);
        uint fb = fn.Item1 != 0 ? fn.Item1 : fnRva;
        uint fe = fn.Item2 != 0 ? fn.Item2 : fnRva + 2048;
        int s = RvaToOff(fb);
        int e = RvaToOff(fe);
        var slots = new Dictionary<int, uint>();
        // Track last LEA r64, [rip+disp32] per register index (0=rax,1=rcx,2=rdx,3=rbx,4=rsp,5=rbp,6=rsi,7=rdi,8..15)
        var regVal = new uint[16];
        var regValid = new bool[16];
        int i = s;
        while (i < e - 4) {
            uint cur = textVA + (uint)(i - textPtr);
            // Check 48/4C 8D modrm disp32  (LEA r64, [rip+disp32])
            if ((img[i] == 0x48 || img[i] == 0x4C) && img[i + 1] == 0x8D && (img[i + 2] & 0xC7) == 0x05) {
                int reg = ((img[i] == 0x4C) ? 8 : 0) + ((img[i + 2] >> 3) & 7);
                int disp = BitConverter.ToInt32(img, i + 3);
                uint target = (uint)((long)(cur + 7) + disp);
                regVal[reg] = target;
                regValid[reg] = true;
                if (defaultStubRva == 0 && i < s + 32) defaultStubRva = target;
                i += 7;
                continue;
            }
            // Check 48/4C 89 modrm [rcx + disp]  (MOV [rcx+...], r64)
            if ((img[i] == 0x48 || img[i] == 0x4C) && img[i + 1] == 0x89) {
                byte m = img[i + 2];
                int mod = m >> 6;
                int rm = m & 7;
                int reg = ((img[i] == 0x4C) ? 8 : 0) + ((m >> 3) & 7);
                if (rm == 1 && mod != 3) {
                    int offVal = -1;
                    int instLen = 3;
                    if (mod == 0) { offVal = 0; instLen = 3; }
                    else if (mod == 1) { offVal = (sbyte)img[i + 3]; instLen = 4; }
                    else if (mod == 2) { offVal = BitConverter.ToInt32(img, i + 3); instLen = 7; }
                    if (offVal >= 0 && offVal < 0x7D0 && (offVal % 8) == 0 && regValid[reg]) {
                        slots[offVal / 8] = regVal[reg];
                    }
                    i += instLen;
                    continue;
                }
            }
            // Check C7 / C6 zero store? 48 C7 41 disp8 00000000 or 48 C7 81 disp32 00000000
            if (img[i] == 0x48 && img[i + 1] == 0xC7) {
                byte m = img[i + 2];
                int mod = m >> 6;
                int rm = m & 7;
                int regop = (m >> 3) & 7;
                if (rm == 1 && regop == 0) {
                    if (mod == 0) {
                        uint imm = BitConverter.ToUInt32(img, i + 3);
                        slots[0] = imm;
                        i += 7; continue;
                    } else if (mod == 1) {
                        int offVal = (sbyte)img[i + 3];
                        uint imm = BitConverter.ToUInt32(img, i + 4);
                        if (offVal >= 0 && offVal < 0x7D0 && (offVal % 8) == 0) slots[offVal / 8] = imm;
                        i += 8; continue;
                    } else if (mod == 2) {
                        int offVal = BitConverter.ToInt32(img, i + 3);
                        uint imm = BitConverter.ToUInt32(img, i + 7);
                        if (offVal >= 0 && offVal < 0x7D0 && (offVal % 8) == 0) slots[offVal / 8] = imm;
                        i += 11; continue;
                    }
                }
            }
            i++;
        }
        return slots;
    }

    static FuncDump InspectFunc(string name, uint rva, int maxBytesForHex) {
        var fn = GetFn(rva);
        uint fb = fn.Item1 != 0 ? fn.Item1 : rva;
        uint fe = fn.Item2 != 0 ? fn.Item2 : rva + (uint)maxBytesForHex;
        int sz = (int)(fe - fb);
        int s = RvaToOff(fb);
        int e = RvaToOff(fe);
        var calls = new List<string>();
        var ripRefs = new List<string>();
        var strs = CollectStringsInRange(fb, fe);
        for (int j = s; j < e - 7; j++) {
            uint cur = textVA + (uint)(j - textPtr);
            if (img[j] == 0xE8) {
                uint tgt = (uint)((long)(cur + 5) + BitConverter.ToInt32(img, j + 1));
                if (tgt >= textVA && tgt < textVA + textSize)
                    calls.Add(string.Format("0x{0:X}->0x{1:X}", cur, tgt));
            }
            // Check 6-byte RIP-relative modrm=00/rm=101: 0F B6 05 / 8A 05 / 88 05 / C6 05 / 8B / 8D / 48 8B / 48 8D / 48 89 / 89 05
            byte b0 = img[j];
            if ((b0 == 0x8B || b0 == 0x89 || b0 == 0x8D || b0 == 0x88 || b0 == 0x8A || b0 == 0x39 || b0 == 0x3B) && (img[j + 1] & 0xC7) == 0x05) {
                uint tgt = (uint)((long)(cur + 6) + BitConverter.ToInt32(img, j + 2));
                if (tgt >= dataVA && tgt < dataVA + 0x900000)
                    ripRefs.Add(string.Format("0x{0:X} [op={1:X2}] -> 0x{2:X}", cur, b0, tgt));
            }
            if (b0 == 0x0F && (img[j + 1] == 0xB6 || img[j + 1] == 0x95) && (img[j + 2] & 0xC7) == 0x05) {
                uint tgt = (uint)((long)(cur + 7) + BitConverter.ToInt32(img, j + 3));
                if (tgt >= dataVA && tgt < dataVA + 0x900000)
                    ripRefs.Add(string.Format("0x{0:X} [op=0F {1:X2}] -> 0x{2:X}", cur, img[j + 1], tgt));
            }
            if (b0 == 0xC6 && img[j + 1] == 0x05) {
                uint tgt = (uint)((long)(cur + 7) + BitConverter.ToInt32(img, j + 2));
                if (tgt >= dataVA && tgt < dataVA + 0x900000)
                    ripRefs.Add(string.Format("0x{0:X} [mov byte, imm=0x{1:X2}] -> 0x{2:X}", cur, img[j + 6], tgt));
            }
        }
        return new FuncDump {
            name = name,
            rva = string.Format("0x{0:X}", fb),
            end_rva = string.Format("0x{0:X}", fe),
            size = sz,
            prologue_hex = HexRange(fb, Math.Min(32, sz)),
            raw_hex = HexRange(fb, Math.Min(maxBytesForHex, sz)),
            calls = calls,
            rip_mem_refs = ripRefs,
            strings = strs
        };
    }

    static List<uint> FindStringXrefs(uint strRva) {
        var list = new List<uint>();
        int s = (int)textPtr, e = (int)(textPtr + textSize - 6);
        for (int i = s; i < e; i++) {
            if ((img[i] == 0x8D || img[i] == 0x8B) && (img[i + 1] & 0xC7) == 0x05) {
                uint cur = textVA + (uint)(i - textPtr);
                uint tgt = (uint)((long)(cur + 6) + BitConverter.ToInt32(img, i + 2));
                if (tgt == strRva) list.Add(cur);
            }
        }
        return list;
    }

    public static Dictionary<string, object> Extract(string path) {
        img = File.ReadAllBytes(path);
        int peOff = BitConverter.ToInt32(img, 0x3C);
        int numSec = BitConverter.ToUInt16(img, peOff + 6);
        int optSize = BitConverter.ToUInt16(img, peOff + 20);
        int secOff = peOff + 24 + optSize;
        for (int i = 0; i < numSec; i++) {
            int o = secOff + i * 40;
            string name = Encoding.ASCII.GetString(img, o, 8).TrimEnd('\0');
            uint vs = BitConverter.ToUInt32(img, o + 8);
            uint va = BitConverter.ToUInt32(img, o + 12);
            uint rs = BitConverter.ToUInt32(img, o + 16);
            uint rp = BitConverter.ToUInt32(img, o + 20);
            if (name == ".text") { textVA = va; textPtr = rp; textSize = rs; }
            else if (name == ".rdata") { rdataVA = va; rdataPtr = rp; rdataSize = rs; }
            else if (name == ".data") { dataVA = va; dataPtr = rp; dataSize = vs > rs ? vs : rs; }
            else if (name == ".pdata") { pdataPtr = rp; pdataSize = rs; }
        }
        int fnCount = (int)(pdataSize / 12);
        fnBegin = new uint[fnCount];
        fnEnd = new uint[fnCount];
        for (int i = 0; i < fnCount; i++) {
            fnBegin[i] = BitConverter.ToUInt32(img, (int)pdataPtr + i * 12);
            fnEnd[i] = BitConverter.ToUInt32(img, (int)pdataPtr + i * 12 + 4);
        }

        uint def11, def12, defVk;
        var s11 = ParseFillTable(0x4B95770, out def11);
        var s12 = ParseFillTable(0x4B965D0, out def12);
        var sVk = ParseFillTable(0x4B97440, out defVk);

        // Count direct .text refs per d3di offset
        var d3diRefCount = new int[250];
        int tEnd = (int)(textPtr + textSize - 7);
        for (int i = (int)textPtr; i < tEnd; i++) {
            byte b = img[i];
            if ((b == 0xFF && (img[i+1] == 0x15 || img[i+1] == 0x25)) || ((b == 0x8B || b == 0x8D) && (img[i+1] & 0xC7) == 0x05)) {
                uint cur = textVA + (uint)(i - textPtr);
                uint tgt = (uint)((long)(cur + 6) + BitConverter.ToInt32(img, i + 2));
                if (tgt >= 0x8038E18 && tgt < 0x80395E8) {
                    uint off = tgt - 0x8038E18;
                    if ((off % 8) == 0) d3diRefCount[off / 8]++;
                }
            }
        }

        var slotList = new List<SlotEntry>();
        var dx11StrCache = new Dictionary<uint, List<string>>();
        for (int idx = 0; idx < 250; idx++) {
            uint r11 = s11.ContainsKey(idx) ? s11[idx] : def11;
            uint r12 = s12.ContainsKey(idx) ? s12[idx] : def12;
            uint rVk = sVk.ContainsKey(idx) ? sVk[idx] : defVk;
            var fn11 = GetFn(r11);
            if (!dx11StrCache.ContainsKey(r11)) {
                dx11StrCache[r11] = CollectStringsInRange(fn11.Item1, fn11.Item2);
            }
            slotList.Add(new SlotEntry {
                index = idx,
                offset_hex = string.Format("0x{0:X3}", idx * 8),
                dx11_rva = string.Format("0x{0:X}", r11),
                dx11_size = fn11.Item2 > fn11.Item1 ? (int)(fn11.Item2 - fn11.Item1) : 0,
                dx12_rva = string.Format("0x{0:X}", r12),
                vulkan_rva = string.Format("0x{0:X}", rVk),
                direct_text_refs = d3diRefCount[idx],
                strings = dx11StrCache[r11]
            });
        }

        // Find acesApp_actScene xref ("acesApp_actScene" at 0x783B1E3)
        var actSceneXrefs = FindStringXrefs(0x783B1E3);
        var syncTimeXrefs = FindStringXrefs(0x783C959);

        var funcs = new List<FuncDump>();
        funcs.Add(InspectFunc("select_driver", 0x309B7A0, 128));
        funcs.Add(InspectFunc("d3d::init_driver", 0x309DBE0, 224));
        funcs.Add(InspectFunc("d3d::init_video", 0x309D8B0, 320));
        funcs.Add(InspectFunc("dx11::init_video", 0x4B8C360, 128));
        funcs.Add(InspectFunc("dagor_init_video", 0x44E3770, 281));
        funcs.Add(InspectFunc("Win32Window::init", 0x44E3890, 256));
        funcs.Add(InspectFunc("wtx_user_dir_1", 0x50D7BD0, 128));
        funcs.Add(InspectFunc("wtx_user_dir_2", 0x50D7E00, 128));
        foreach (var xr in actSceneXrefs) {
            var fn = GetFn(xr);
            funcs.Add(InspectFunc(string.Format("acesApp_actScene_xref_0x{0:X}", xr), fn.Item1 != 0 ? fn.Item1 : xr, 128));
        }

        var result = new Dictionary<string, object>();
        result["aces_size"] = img.Length;
        result["d3di_rva"] = "0x8038E18";
        result["d3di_slot_count"] = 250;
        result["d3d_desc_rva"] = "0x80395E8";
        result["d3d_desc_size"] = 208;
        result["active_driver_rva"] = "0x7B1E290";
        result["dx11_default_stub_rva"] = string.Format("0x{0:X}", def11);
        result["dx12_default_stub_rva"] = string.Format("0x{0:X}", def12);
        result["vulkan_default_stub_rva"] = string.Format("0x{0:X}", defVk);
        result["acesApp_actScene_xrefs"] = actSceneXrefs.ConvertAll(x => string.Format("0x{0:X}", x));
        result["get_sync_time_xrefs"] = syncTimeXrefs.ConvertAll(x => string.Format("0x{0:X}", x));
        result["functions"] = funcs;
        result["d3di_slots"] = slotList;
        return result;
    }
}
'@

Add-Type -TypeDefinition $code
$res = [A1BinaryExtractor]::Extract($AcesPath)
$outDir = Split-Path $OutPath -Parent
if (-not (Test-Path -LiteralPath $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }
$res | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $OutPath -Encoding UTF8

Write-Output "Wrote $OutPath"
Write-Output "dx11 default stub: $($res.dx11_default_stub_rva)"
Write-Output "acesApp_actScene xrefs: $($res.acesApp_actScene_xrefs -join ', ')"
Write-Output "get_sync_time xrefs: $($res.get_sync_time_xrefs -join ', ')"
Write-Output "=== KEY FUNCTIONS ==="
$res.functions | ForEach-Object {
    Write-Output "$($_.name) [$($_.rva)..$($_.end_rva)] size=$($_.size) prologue=$($_.prologue_hex)"
    if ($_.rip_mem_refs.Count -gt 0) {
        Write-Output "  rip_mem_refs: $($_.rip_mem_refs -join '; ')"
    }
}
Write-Output "=== REFERENCED d3di SLOTS WITH STRINGS OR >=5 REFS ==="
$res.d3di_slots | Where-Object { $_.direct_text_refs -gt 0 -or $_.dx11_rva -ne $res.dx11_default_stub_rva } |
    ForEach-Object {
        $s = if ($_.strings.Count -gt 0) { " | str: $(($_.strings | Select-Object -First 4) -join '; ')" } else { '' }
        "slot $($_.index,3) ($($_.offset_hex)) refs=$($_.direct_text_refs,4) dx11=$($_.dx11_rva) sz=$($_.dx11_size)$s"
    }
