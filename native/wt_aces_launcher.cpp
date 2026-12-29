#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

struct EnumPidCtx {
    DWORD pid;
    int total_windows;
    int visible_windows;
    int captured;
    char summary[1024];
};

static BOOL CALLBACK enum_pid_cb(HWND hwnd, LPARAM lp) {
    EnumPidCtx* ctx = (EnumPidCtx*)lp;
    DWORD wpid = 0;
    GetWindowThreadProcessId(hwnd, &wpid);
    if (wpid == ctx->pid) {
        bool vis = IsWindowVisible(hwnd) != FALSE;
        ctx->total_windows++;
        if (vis) ctx->visible_windows++;
        if (ctx->captured < 8) {
            char cls[64] = {0}, title[64] = {0};
            GetClassNameA(hwnd, cls, sizeof(cls) - 1);
            GetWindowTextA(hwnd, title, sizeof(title) - 1);
            size_t len = strlen(ctx->summary);
            if (len + 160 < sizeof(ctx->summary)) {
                snprintf(ctx->summary + len, sizeof(ctx->summary) - len,
                         "%s[%s '%s' vis=%d]", len ? "; " : "", cls, title, vis ? 1 : 0);
            }
            ctx->captured++;
        }
    }
    return TRUE;
}

static bool inject_dll(HANDLE hProc, const wchar_t* dll_path) {
    size_t bytes = (wcslen(dll_path) + 1) * sizeof(wchar_t);
    LPVOID remote_mem = VirtualAllocEx(hProc, NULL, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!remote_mem) {
        fprintf(stderr, "VirtualAllocEx failed: %lu\n", (unsigned long)GetLastError());
        return false;
    }
    if (!WriteProcessMemory(hProc, remote_mem, dll_path, bytes, NULL)) {
        fprintf(stderr, "WriteProcessMemory failed: %lu\n", (unsigned long)GetLastError());
        VirtualFreeEx(hProc, remote_mem, 0, MEM_RELEASE);
        return false;
    }
    HMODULE k32 = GetModuleHandleW(L"kernel32.dll");
    FARPROC load_lib = GetProcAddress(k32, "LoadLibraryW");
    HANDLE hThread = CreateRemoteThread(hProc, NULL, 0, (LPTHREAD_START_ROUTINE)load_lib, remote_mem, 0, NULL);
    if (!hThread) {
        fprintf(stderr, "CreateRemoteThread failed: %lu\n", (unsigned long)GetLastError());
        VirtualFreeEx(hProc, remote_mem, 0, MEM_RELEASE);
        return false;
    }
    WaitForSingleObject(hThread, 10000);
    DWORD exit_mod = 0;
    GetExitCodeThread(hThread, &exit_mod);
    CloseHandle(hThread);
    VirtualFreeEx(hProc, remote_mem, 0, MEM_RELEASE);
    if (exit_mod == 0) {
        fprintf(stderr, "Remote LoadLibraryW returned NULL!\n");
        return false;
    }
    return true;
}

static void create_dirs_recursive(const char* path) {
    char tmp[MAX_PATH];
    strncpy(tmp, path, sizeof(tmp) - 1);
    tmp[sizeof(tmp) - 1] = '\0';
    for (char* p = tmp; *p; ++p) {
        if (*p == '/' || *p == '\\') {
            char c = *p;
            *p = '\0';
            if (strlen(tmp) > 2) CreateDirectoryA(tmp, NULL);
            *p = c;
        }
    }
    CreateDirectoryA(tmp, NULL);
}

static void ascii_to_wide(const char* src, wchar_t* dst, size_t cap) {
    MultiByteToWideChar(CP_UTF8, 0, src, -1, dst, (int)cap);
}

int main(int argc, char** argv) {
    setvbuf(stdout, NULL, _IONBF, 0);
    const char* aces_path = "D:\\Program Files (x86)\\WarThunder\\win64\\aces.exe";
    char default_dll[MAX_PATH] = {0};
    char exe_dir[MAX_PATH] = {0};
    GetModuleFileNameA(NULL, exe_dir, sizeof(exe_dir));
    char* last_sep = strrchr(exe_dir, '\\');
    if (last_sep) *last_sep = '\0';
    snprintf(default_dll, sizeof(default_dll), "%s\\wt_aces_headless.dll", exe_dir);

    const char* dll_path = default_dll;
    const char* runtime_dir = "E:\\GPT Work\\wt-aces-server\\runtime\\a1-probe";
    const char* mission_file = "gamedata/missions/cta/tanks/poland/aaa_poland_dom.blk";
    bool mission_file_explicit = false;
    const char* mission_override_arg = "";
    const char* mission_type = "domination";
    const char* mission_level = "levels/avg_poland.bin";
    const char* environment = "Day";
    const char* weather = "clear";
    const char* mission_desc_arg = NULL;
    bool respawn_mode = false;
    const char* econ_url = "";
    const char* mission_name = "";
    const char* loc_name = "";
    const char* difficulty = "realistic";
    int time_limit = 25;
    int score_limit = 16000;
    const char* role = "offline";
    const char* bind_ip = "0.0.0.0";
    const char* connect_ip = "127.0.0.1";
    int port = 20010;
    unsigned long long session_id = 123456ULL;
    const char* room_key = "";
    long long user_id = -1;
    const char* nick = "";
    int game_mode = 12; // GM_SKIRMISH
    int timeout_sec = 25;
    const char* exit_mode = "graceful";
    int graceful_wait_sec = 8;
    int metrics_interval_sec = 5;
    double drive_throttle = 0.0;
    double drive_steer = 0.0;
    double drive_delay_sec = 3.0;
    double drive_duration_sec = 10.0;
    double fire_delay_sec = -1.0;
    double fire_duration_sec = 1.0;
    const char* aim_target = "";
    bool windowed = false;
    bool sound_enabled = false;
    const char* resolution = "800 x 600";
    const char* quality = "low";
    int tick_hz = -1; // -1 = auto (headless: 60, windowed: 0)
    int disconnect_cleanup_sec = 5; // >=0 grace sec, -1 disable auto cleanup
    int max_players = 32; // clamped to 2..32
    int exit_on_settle_sec = -1; // >=0 auto quit after native settlement, -1 disabled
    const char* lobby_server_ip = "127.0.0.1";
    int pubcfg_port = 43173;
    const char* vanilla_dir = "";
    const char* ca_bundle = "";
    const char* rsa_der = "";
    const char* rsa_pem = "";
    bool auto_login = false;

    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--aces") == 0 && i + 1 < argc) {
            aces_path = argv[++i];
        } else if (strcmp(argv[i], "--dll") == 0 && i + 1 < argc) {
            dll_path = argv[++i];
        } else if (strcmp(argv[i], "--runtime") == 0 && i + 1 < argc) {
            runtime_dir = argv[++i];
        } else if (strcmp(argv[i], "--mission-file") == 0 && i + 1 < argc) {
            mission_file = argv[++i];
            mission_file_explicit = true;
        } else if (strcmp(argv[i], "--mission-override") == 0 && i + 1 < argc) {
            mission_override_arg = argv[++i];
        } else if (strcmp(argv[i], "--mission-type") == 0 && i + 1 < argc) {
            mission_type = argv[++i];
        } else if (strcmp(argv[i], "--level") == 0 && i + 1 < argc) {
            mission_level = argv[++i];
        } else if (strcmp(argv[i], "--environment") == 0 && i + 1 < argc) {
            environment = argv[++i];
        } else if (strcmp(argv[i], "--weather") == 0 && i + 1 < argc) {
            weather = argv[++i];
        } else if (strcmp(argv[i], "--game-mode") == 0 && i + 1 < argc) {
            game_mode = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--mission-desc") == 0 && i + 1 < argc) {
            mission_desc_arg = argv[++i];
        } else if (strcmp(argv[i], "--role") == 0 && i + 1 < argc) {
            role = argv[++i];
        } else if (strcmp(argv[i], "--bind-ip") == 0 && i + 1 < argc) {
            bind_ip = argv[++i];
        } else if (strcmp(argv[i], "--connect-ip") == 0 && i + 1 < argc) {
            connect_ip = argv[++i];
        } else if (strcmp(argv[i], "--port") == 0 && i + 1 < argc) {
            port = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--session-id") == 0 && i + 1 < argc) {
            session_id = _strtoui64(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--key") == 0 && i + 1 < argc) {
            room_key = argv[++i];
        } else if (strcmp(argv[i], "--user-id") == 0 && i + 1 < argc) {
            user_id = _strtoi64(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--nick") == 0 && i + 1 < argc) {
            nick = argv[++i];
        } else if (strcmp(argv[i], "--timeout-sec") == 0 && i + 1 < argc) {
            timeout_sec = atoi(argv[++i]);
            if (timeout_sec < 0) timeout_sec = 0;
        } else if (strcmp(argv[i], "--exit-mode") == 0 && i + 1 < argc) {
            exit_mode = argv[++i];
        } else if (strcmp(argv[i], "--graceful-wait-sec") == 0 && i + 1 < argc) {
            graceful_wait_sec = atoi(argv[++i]);
            if (graceful_wait_sec <= 0) graceful_wait_sec = 8;
        } else if (strcmp(argv[i], "--metrics-interval-sec") == 0 && i + 1 < argc) {
            metrics_interval_sec = atoi(argv[++i]);
            if (metrics_interval_sec <= 0) metrics_interval_sec = 5;
        } else if (strcmp(argv[i], "--drive-throttle") == 0 && i + 1 < argc) {
            drive_throttle = atof(argv[++i]);
        } else if (strcmp(argv[i], "--drive-steer") == 0 && i + 1 < argc) {
            drive_steer = atof(argv[++i]);
        } else if (strcmp(argv[i], "--drive-delay-sec") == 0 && i + 1 < argc) {
            drive_delay_sec = atof(argv[++i]);
        } else if (strcmp(argv[i], "--drive-duration-sec") == 0 && i + 1 < argc) {
            drive_duration_sec = atof(argv[++i]);
        } else if (strcmp(argv[i], "--fire-delay-sec") == 0 && i + 1 < argc) {
            fire_delay_sec = atof(argv[++i]);
        } else if (strcmp(argv[i], "--fire-duration-sec") == 0 && i + 1 < argc) {
            fire_duration_sec = atof(argv[++i]);
        } else if (strcmp(argv[i], "--aim-target") == 0 && i + 1 < argc) {
            aim_target = argv[++i];
        } else if (strcmp(argv[i], "--windowed") == 0) {
            windowed = true;
        } else if (strcmp(argv[i], "--sound") == 0) {
            sound_enabled = true;
        } else if (strcmp(argv[i], "--resolution") == 0 && i + 1 < argc) {
            resolution = argv[++i];
        } else if (strcmp(argv[i], "--quality") == 0 && i + 1 < argc) {
            quality = argv[++i];
        } else if (strcmp(argv[i], "--tick-hz") == 0 && i + 1 < argc) {
            tick_hz = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--disconnect-cleanup-sec") == 0 && i + 1 < argc) {
            disconnect_cleanup_sec = atoi(argv[++i]);
            if (disconnect_cleanup_sec < -1) disconnect_cleanup_sec = -1;
        } else if (strcmp(argv[i], "--max-players") == 0 && i + 1 < argc) {
            max_players = atoi(argv[++i]);
            if (max_players < 2) max_players = 2;
            if (max_players > 32) max_players = 32;
        } else if (strcmp(argv[i], "--exit-on-settle-sec") == 0 && i + 1 < argc) {
            exit_on_settle_sec = atoi(argv[++i]);
            if (exit_on_settle_sec < -1) exit_on_settle_sec = -1;
        } else if (strcmp(argv[i], "--lobby-server-ip") == 0 && i + 1 < argc) {
            lobby_server_ip = argv[++i];
        } else if (strcmp(argv[i], "--pubcfg-port") == 0 && i + 1 < argc) {
            pubcfg_port = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--vanilla-dir") == 0 && i + 1 < argc) {
            vanilla_dir = argv[++i];
        } else if (strcmp(argv[i], "--ca-bundle") == 0 && i + 1 < argc) {
            ca_bundle = argv[++i];
        } else if (strcmp(argv[i], "--rsa-der") == 0 && i + 1 < argc) {
            rsa_der = argv[++i];
        } else if (strcmp(argv[i], "--rsa-pem") == 0 && i + 1 < argc) {
            rsa_pem = argv[++i];
        } else if (strcmp(argv[i], "--auto-login") == 0) {
            auto_login = true;
        } else if (strcmp(argv[i], "--respawn-mode") == 0) {
            respawn_mode = true;
        } else if (strcmp(argv[i], "--econ-url") == 0 && i + 1 < argc) {
            econ_url = argv[++i];
        } else if (strcmp(argv[i], "--mission-name") == 0 && i + 1 < argc) {
            mission_name = argv[++i];
        } else if (strcmp(argv[i], "--loc-name") == 0 && i + 1 < argc) {
            loc_name = argv[++i];
        } else if (strcmp(argv[i], "--difficulty") == 0 && i + 1 < argc) {
            difficulty = argv[++i];
        } else if (strcmp(argv[i], "--time-limit") == 0 && i + 1 < argc) {
            time_limit = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--score-limit") == 0 && i + 1 < argc) {
            score_limit = atoi(argv[++i]);
        }
    }

    bool is_lobby = (strcmp(role, "lobby") == 0);
    if (is_lobby) {
        windowed = true;
    } else if (windowed && strcmp(role, "peer") != 0) {
        fprintf(stderr, "WARNING: --windowed is only permitted for role=peer|lobby; ignoring for role=%s.\n", role);
        windowed = false;
    }

    if (strcmp(quality, "ultralow") != 0 && strcmp(quality, "low") != 0 &&
        strcmp(quality, "medium") != 0 && strcmp(quality, "high") != 0) {
        fprintf(stderr, "WARNING: invalid --quality '%s'; falling back to 'low'.\n", quality);
        quality = "low";
    }

    char res_norm[128];
    strncpy(res_norm, resolution, sizeof(res_norm) - 1);
    res_norm[sizeof(res_norm) - 1] = '\0';
    {
        unsigned rw = 0, rh = 0;
        char trail = 0;
        if (strstr(res_norm, " x ") == NULL &&
            (sscanf(res_norm, "%ux%u%c", &rw, &rh, &trail) == 2 ||
             sscanf(res_norm, "%uX%u%c", &rw, &rh, &trail) == 2) &&
            rw >= 320 && rh >= 240) {
            snprintf(res_norm, sizeof(res_norm), "%u x %u", rw, rh);
        }
    }
    resolution = res_norm;

    if (tick_hz < 0) {
        tick_hz = windowed ? 0 : 60;
    } else if (tick_hz > 0 && tick_hz < 10) {
        tick_hz = 10;
    } else if (tick_hz > 240) {
        tick_hz = 240;
    }

    char user_dir[MAX_PATH];
    snprintf(user_dir, sizeof(user_dir), "%s\\user", runtime_dir);
    create_dirs_recursive(user_dir);

    char game_logs_dir[MAX_PATH];
    snprintf(game_logs_dir, sizeof(game_logs_dir), "%s\\game_logs", runtime_dir);
    create_dirs_recursive(game_logs_dir);

    char cache_dir[MAX_PATH];
    snprintf(cache_dir, sizeof(cache_dir), "%s\\cache", runtime_dir);
    create_dirs_recursive(cache_dir);

    if (is_lobby) {
        char cfg_path[MAX_PATH];
        snprintf(cfg_path, sizeof(cfg_path), "%s\\config.blk", runtime_dir);
        FILE* cf = fopen(cfg_path, "wb");
        if (!cf) {
            fprintf(stderr, "Failed to write lobby config.blk: %s\n", cfg_path);
            return 1;
        }
        fprintf(cf,
                "language:t=\"Chinese\"\r\n"
                "graphicsQuality:t=\"%s\"\r\n"
                "forcedLauncher:i=1\r\n"
                "use_eac:b=no\r\n"
                "enableEmbeddedBrowser:b=no\r\n\r\n"
                "video{\r\n"
                "  driver:t=\"dx11\"\r\n"
                "  mode:t=\"windowed\"\r\n"
                "  resolution:t=\"%s\"\r\n"
                "  windowed:b=yes\r\n"
                "  vsync:b=no\r\n"
                "}\r\n\r\n"
                "sound{\r\n"
                "  fmod_sound_enable:b=%s\r\n"
                "  speakerMode:t=\"auto\"\r\n"
                "}\r\n\r\n"
                "debug{\r\n"
                "  disableNetwork:b=no\r\n"
                "  offlineConfigs:b=no\r\n"
                "  disableMenu:b=no\r\n"
                "  netLogerr:b=no\r\n"
                "  enableCrashReport:b=no\r\n"
                "  netTelemetry:b=no\r\n"
                "  runningMultClients:b=yes\r\n"
                "}\r\n\r\n"
                "network{\r\n"
                "  publicConfigsUrl:t=\"http://%s:%d/public-configs/\"\r\n"
                "}\r\n\r\n"
                "yunetwork{\r\n"
                "  curCircuit:t=\"production\"\r\n"
                "  forceAutoLogin:b=%s\r\n"
                "}\r\n",
                quality, resolution, sound_enabled ? "yes" : "no",
                lobby_server_ip, pubcfg_port, auto_login ? "yes" : "no");
        fclose(cf);
    } else {
        char local_play_path[MAX_PATH];
        snprintf(local_play_path, sizeof(local_play_path), "%s\\local-play.blk", runtime_dir);
        FILE* lpf = fopen(local_play_path, "wb");
        if (lpf) {
            fprintf(lpf, "localPlay:b=no\r\n");
            fclose(lpf);
        }
    }

    char log_path[MAX_PATH];
    snprintf(log_path, sizeof(log_path), "%s\\headless.log", runtime_dir);
    DeleteFileA(log_path);

    char report_path[MAX_PATH];
    snprintf(report_path, sizeof(report_path), "%s\\a1-probe-report.json", runtime_dir);
    DeleteFileA(report_path);

    char metrics_path[MAX_PATH];
    snprintf(metrics_path, sizeof(metrics_path), "%s\\metrics.jsonl", runtime_dir);
    DeleteFileA(metrics_path);

    char stop_flag_path[MAX_PATH];
    snprintf(stop_flag_path, sizeof(stop_flag_path), "%s\\graceful_stop.flag", runtime_dir);
    DeleteFileA(stop_flag_path);

    char ctrl_cmd_path[MAX_PATH];
    snprintf(ctrl_cmd_path, sizeof(ctrl_cmd_path), "%s\\control.cmd", runtime_dir);
    DeleteFileA(ctrl_cmd_path);

    char live_state_path[MAX_PATH];
    snprintf(live_state_path, sizeof(live_state_path), "%s\\live_state.json", runtime_dir);
    DeleteFileA(live_state_path);

    char mission_override_env[MAX_PATH] = {0};
    if (mission_override_arg && mission_override_arg[0]) {
        GetFullPathNameA(mission_override_arg, MAX_PATH, mission_override_env, NULL);
    } else if (mission_file && mission_file[0] && (strcmp(role, "peer") != 0 || mission_file_explicit)) {
        DWORD attr = GetFileAttributesA(mission_file);
        if (attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_DIRECTORY) == 0) {
            GetFullPathNameA(mission_file, MAX_PATH, mission_override_env, NULL);
        }
    }

    char mission_desc_fwd[MAX_PATH] = {0};
    if (!is_lobby && strcmp(role, "peer") != 0) {
        char mission_desc_path[MAX_PATH];
        if (mission_desc_arg && mission_desc_arg[0]) {
            strncpy(mission_desc_path, mission_desc_arg, sizeof(mission_desc_path) - 1);
            mission_desc_path[sizeof(mission_desc_path) - 1] = '\0';
        } else {
            snprintf(mission_desc_path, sizeof(mission_desc_path), "%s\\mission_desc.blk", runtime_dir);
            FILE* mf = fopen(mission_desc_path, "wb");
            if (!mf) {
                fprintf(stderr, "Failed to write mission descriptor: %s\n", mission_desc_path);
                return 1;
            }
            char portable_mis_file[MAX_PATH];
            DWORD mf_attr = GetFileAttributesA(mission_file);
            if (mf_attr != INVALID_FILE_ATTRIBUTES && (mf_attr & FILE_ATTRIBUTE_DIRECTORY) == 0) {
                const char* s1 = strrchr(mission_file, '\\');
                const char* s2 = strrchr(mission_file, '/');
                const char* b = (s1 > s2 ? s1 : s2);
                b = b ? (b + 1) : mission_file;
                snprintf(portable_mis_file, sizeof(portable_mis_file), "wt_aces_missions/%s", b);
            } else {
                strncpy(portable_mis_file, mission_file, sizeof(portable_mis_file) - 1);
                portable_mis_file[sizeof(portable_mis_file) - 1] = '\0';
            }
            if (strcmp(role, "host") == 0 && respawn_mode) {
                char derived_name[128] = {0};
                if (mission_name && mission_name[0]) {
                    strncpy(derived_name, mission_name, sizeof(derived_name) - 1);
                } else {
                    const char* s1 = strrchr(mission_file, '\\');
                    const char* s2 = strrchr(mission_file, '/');
                    const char* b = (s1 > s2 ? s1 : s2);
                    b = b ? (b + 1) : mission_file;
                    strncpy(derived_name, b, sizeof(derived_name) - 1);
                    char* dot = strrchr(derived_name, '.');
                    if (dot) *dot = '\0';
                }
                const char* eff_loc = (loc_name && loc_name[0]) ? loc_name : derived_name;
                fprintf(mf,
                        "name:t=\"%s\"\r\n"
                        "locName:t=\"%s\"\r\n"
                        "mis_file:t=\"%s\"\r\n"
                        "url:t=\"\"\r\n"
                        "level:t=\"%s\"\r\n"
                        "type:t=\"%s\"\r\n"
                        "difficulty:t=\"%s\"\r\n"
                        "_gameMode:i=%d\r\n"
                        "_gameType:i=328124\r\n"
                        "environment:t=\"%s\"\r\n"
                        "weather:t=\"%s\"\r\n"
                        "restoreType:t=\"attempts\"\r\n"
                        "optionalTakeOff:b=no\r\n"
                        "timeLimit:i=%d\r\n"
                        "scoreLimit:i=%d\r\n"
                        "esTTL:i=1800\r\n"
                        "localMP:b=yes\r\n"
                        "maxPlayers:i=%d\r\n"
                        "allowJIP:b=yes\r\n"
                        "allowEmptyTeams:b=yes\r\n"
                        "isBotsAllowed:b=no\r\n"
                        "slotMultiSpawn:b=yes\r\n"
                        "needShowLockedSlots:b=yes\r\n"
                        "allowSpare:b=yes\r\n"
                        "arcadeCountry:b=yes\r\n"
                        "noRespawns:b=no\r\n"
                        "maxRespawns:i=-1\r\n"
                        "gt_versus:b=yes\r\n"
                        "gt_use_stats:b=yes\r\n"
                        "gt_mp_tickets:b=yes\r\n"
                        "gt_mp_capture:b=yes\r\n"
                        "gt_reload_explosives:b=yes\r\n"
                        "country_axis:t=\"germany\"\r\n"
                        "country_allies:t=\"usa\"\r\n",
                        derived_name, eff_loc, portable_mis_file,
                        (mission_level && mission_level[0]) ? mission_level : "levels/avg_poland.bin",
                        mission_type, (difficulty && difficulty[0]) ? difficulty : "realistic",
                        game_mode, environment, weather, time_limit, score_limit, max_players);
            } else {
                fprintf(mf,
                        "name:t=\"a1_headless_probe\"\r\n"
                        "type:t=\"%s\"\r\n",
                        mission_type);
                if (mission_level && mission_level[0]) {
                    fprintf(mf, "level:t=\"%s\"\r\n", mission_level);
                }
                fprintf(mf,
                        "mis_file:t=\"%s\"\r\n"
                        "_gameMode:i=%d\r\n"
                        "environment:t=\"%s\"\r\n"
                        "weather:t=\"%s\"\r\n"
                        "difficulty:t=\"realistic\"\r\n",
                        portable_mis_file, game_mode, environment, weather);
                if (strcmp(role, "host") == 0) {
                    fprintf(mf,
                            "localMP:b=yes\r\n"
                            "maxPlayers:i=%d\r\n"
                            "allowJIP:b=yes\r\n"
                            "allowEmptyTeams:b=yes\r\n"
                            "gt_versus:b=yes\r\n"
                            "gt_use_stats:b=yes\r\n"
                            "gt_mp_tickets:b=yes\r\n"
                            "gt_mp_capture:b=yes\r\n",
                            max_players);
                }
            }
            fclose(mf);
        }
        strncpy(mission_desc_fwd, mission_desc_path, sizeof(mission_desc_fwd) - 1);
        mission_desc_fwd[sizeof(mission_desc_fwd) - 1] = '\0';
        for (char* p = mission_desc_fwd; *p; ++p) if (*p == '\\') *p = '/';
    }

    if (strcmp(role, "peer") == 0) {
        if (user_id < 0) user_id = 1001;
        if (!nick[0]) nick = "Peer1";
    }

    char port_str[32], sid_str[64], uid_str[64];
    char thr_str[32], str_str[32], dly_str[32], dur_str[32];
    char fdly_str[32], fdur_str[32];
    snprintf(port_str, sizeof(port_str), "%d", port);
    snprintf(sid_str, sizeof(sid_str), "%llu", session_id);
    snprintf(uid_str, sizeof(uid_str), "%lld", user_id);
    snprintf(thr_str, sizeof(thr_str), "%.4f", drive_throttle);
    snprintf(str_str, sizeof(str_str), "%.4f", drive_steer);
    snprintf(dly_str, sizeof(dly_str), "%.4f", drive_delay_sec);
    snprintf(dur_str, sizeof(dur_str), "%.4f", drive_duration_sec);
    snprintf(fdly_str, sizeof(fdly_str), "%.4f", fire_delay_sec);
    snprintf(fdur_str, sizeof(fdur_str), "%.4f", fire_duration_sec);

    SetEnvironmentVariableA("WT_ACES_RUNTIME_DIR", runtime_dir);
    SetEnvironmentVariableA("WT_ACES_LOG_PATH", log_path);
    SetEnvironmentVariableA("WT_ACES_MISSION_DESC", mission_desc_fwd);
    SetEnvironmentVariableA("WT_ACES_ROLE", role);
    SetEnvironmentVariableA("WT_ACES_BIND_IP", bind_ip);
    SetEnvironmentVariableA("WT_ACES_CONNECT_IP", connect_ip);
    SetEnvironmentVariableA("WT_ACES_PORT", port_str);
    SetEnvironmentVariableA("WT_ACES_SESSION_ID", sid_str);
    SetEnvironmentVariableA("WT_ACES_ROOM_KEY", room_key);
    SetEnvironmentVariableA("WT_ACES_USER_ID", uid_str);
    SetEnvironmentVariableA("WT_ACES_NICK", nick);
    SetEnvironmentVariableA("WT_ACES_DRIVE_THROTTLE", thr_str);
    SetEnvironmentVariableA("WT_ACES_DRIVE_STEER", str_str);
    SetEnvironmentVariableA("WT_ACES_DRIVE_DELAY_SEC", dly_str);
    SetEnvironmentVariableA("WT_ACES_DRIVE_DURATION_SEC", dur_str);
    SetEnvironmentVariableA("WT_ACES_FIRE_DELAY_SEC", fdly_str);
    SetEnvironmentVariableA("WT_ACES_FIRE_DURATION_SEC", fdur_str);
    SetEnvironmentVariableA("WT_ACES_AIM_TARGET", aim_target);
    SetEnvironmentVariableA("WT_ACES_WINDOWED", windowed ? "1" : "0");
    SetEnvironmentVariableA("WT_ACES_RESPAWN_MODE", respawn_mode ? "1" : "0");
    SetEnvironmentVariableA("WT_ACES_ECON_URL", econ_url);
    char metrics_iv_str[32];
    snprintf(metrics_iv_str, sizeof(metrics_iv_str), "%d", metrics_interval_sec * 1000);
    SetEnvironmentVariableA("WT_ACES_METRICS_INTERVAL_MS", metrics_iv_str);
    char tick_hz_str[16];
    snprintf(tick_hz_str, sizeof(tick_hz_str), "%d", tick_hz);
    SetEnvironmentVariableA("WT_ACES_TICK_HZ", tick_hz_str);
    char dc_clean_str[32];
    snprintf(dc_clean_str, sizeof(dc_clean_str), "%d", disconnect_cleanup_sec < 0 ? -1 : disconnect_cleanup_sec * 1000);
    SetEnvironmentVariableA("WT_ACES_DISCONNECT_CLEANUP_MS", dc_clean_str);
    char settle_str[32];
    snprintf(settle_str, sizeof(settle_str), "%d", exit_on_settle_sec < 0 ? -1 : exit_on_settle_sec * 1000);
    SetEnvironmentVariableA("WT_ACES_EXIT_ON_SETTLE_MS", settle_str);
    SetEnvironmentVariableA("WT_ACES_MISSION_OVERRIDE", mission_override_env);
    if (is_lobby) {
        SetEnvironmentVariableA("WT_ACES_LOBBY_SERVER_IP", lobby_server_ip);
        char pubcfg_port_str[16];
        snprintf(pubcfg_port_str, sizeof(pubcfg_port_str), "%d", pubcfg_port);
        SetEnvironmentVariableA("WT_ACES_PUBCFG_PORT", pubcfg_port_str);
        SetEnvironmentVariableA("WT_ACES_VANILLA_DIR", vanilla_dir);
        SetEnvironmentVariableA("WT_ACES_CA_BUNDLE", ca_bundle);
        SetEnvironmentVariableA("WT_ACES_RSA_DER_PATH", rsa_der);
        SetEnvironmentVariableA("WT_ACES_RSA_PEM_PATH", rsa_pem);
        SetEnvironmentVariableA("HTTP_PROXY", NULL);
        SetEnvironmentVariableA("HTTPS_PROXY", NULL);
        SetEnvironmentVariableA("ALL_PROXY", NULL);
        SetEnvironmentVariableA("http_proxy", NULL);
        SetEnvironmentVariableA("https_proxy", NULL);
        SetEnvironmentVariableA("all_proxy", NULL);
        SetEnvironmentVariableA("NO_PROXY", "*");
        printf("Role=lobby windowed=1 sound=%d quality=%s res='%s' server=%s:%d vanilla='%s' ca='%s' rsa_der='%s' rsa_pem='%s' auto_login=%d\n",
               sound_enabled ? 1 : 0, quality, resolution, lobby_server_ip, pubcfg_port,
               vanilla_dir, ca_bundle, rsa_der, rsa_pem, auto_login ? 1 : 0);
    } else {
        printf("Role=%s windowed=%d sound=%d quality=%s res='%s' port=%s sid=%s bind=%s connect=%s uid=%s nick=%s exit=%s(%ds) metrics=%ds tick_hz=%s dc_cleanup=%ds max_p=%d exit_settle=%ds drive=(%.2f,%.2f @ %.1fs+%.1fs) fire=(%.1fs+%.1fs) aim='%s' desc=%s override=%s\n",
               role, windowed ? 1 : 0, sound_enabled ? 1 : 0, quality, resolution,
               port_str, sid_str, bind_ip, connect_ip, uid_str, nick[0] ? nick : "(none)",
               exit_mode, graceful_wait_sec, metrics_interval_sec, tick_hz_str, disconnect_cleanup_sec,
               max_players, exit_on_settle_sec,
               drive_throttle, drive_steer, drive_delay_sec, drive_duration_sec,
               fire_delay_sec, fire_duration_sec, aim_target,
               mission_desc_fwd[0] ? mission_desc_fwd : "(none)",
               mission_override_env[0] ? mission_override_env : "(none)");
    }

    // Derive working dir as parent of win64 (e.g. E:\WTX)
    char work_dir[MAX_PATH];
    strncpy(work_dir, aces_path, sizeof(work_dir) - 1);
    work_dir[sizeof(work_dir) - 1] = '\0';
    char* p1 = strrchr(work_dir, '\\');
    if (p1) {
        *p1 = '\0';
        char* p2 = strrchr(work_dir, '\\');
        if (p2 && _stricmp(p2 + 1, "win64") == 0) *p2 = '\0';
    }

    wchar_t w_aces[MAX_PATH], w_dll[MAX_PATH], w_work[MAX_PATH], w_res[128], w_qual[32];
    ascii_to_wide(aces_path, w_aces, MAX_PATH);
    ascii_to_wide(dll_path, w_dll, MAX_PATH);
    ascii_to_wide(work_dir, w_work, MAX_PATH);
    ascii_to_wide(resolution, w_res, 128);
    ascii_to_wide(quality, w_qual, 32);

    wchar_t cmd_line[2048];
    if (is_lobby) {
        swprintf(cmd_line, 2048,
                 L"\"%ls\" -forcestart -skip_pkg_validation -nosteam -nobeac -nostatsd "
                 L"-config:enableEmbeddedBrowser:b=no -config:debug/runningMultClients:b=yes",
                 w_aces);
    } else if (windowed) {
        swprintf(cmd_line, 2048,
                 L"\"%ls\" -forcestart -skip_pkg_validation -nosteam -nobeac -nostatsd "
                 L"-config:debug/offlineConfigs:b=yes -config:sound/fmod_sound_enable:b=%ls "
                 L"-config:debug/enableCrashReport:b=no -config:debug/netTelemetry:b=no "
                 L"-config:enableEmbeddedBrowser:b=no -config:ugc/enabled:b=no "
                 L"-config:debug/runningMultClients:b=yes -config:video/driver:t=dx11 -config:video/mode:t=windowed "
                 L"-config:video/windowed:b=yes -config:video/resolution:t=\"%ls\" -config:graphics/quality:t=%ls",
                 w_aces, sound_enabled ? L"yes" : L"no", w_res, w_qual);
    } else {
        swprintf(cmd_line, 2048,
                 L"\"%ls\" -forcestart -skip_pkg_validation -nosteam -nobeac -nostatsd "
                 L"-config:debug/offlineConfigs:b=yes -config:sound/fmod_sound_enable:b=no "
                 L"-config:debug/enableCrashReport:b=no -config:debug/netTelemetry:b=no "
                 L"-config:enableEmbeddedBrowser:b=no -config:ugc/enabled:b=no "
                 L"-config:debug/runningMultClients:b=yes -config:video/driver:t=dx11 -config:video/mode:t=windowed",
                 w_aces);
    }

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    ZeroMemory(&pi, sizeof(pi));
    si.cb = sizeof(si);

    printf("Launching suspended: %s (cwd=%s)\n", aces_path, work_dir);
    if (!CreateProcessW(w_aces, cmd_line, NULL, NULL, FALSE, CREATE_SUSPENDED, NULL, w_work, &si, &pi)) {
        fprintf(stderr, "CreateProcessW failed: %lu\n", (unsigned long)GetLastError());
        return 2;
    }
    printf("Child PID=%lu, injecting %s...\n", (unsigned long)pi.dwProcessId, dll_path);

    if (!inject_dll(pi.hProcess, w_dll)) {
        TerminateProcess(pi.hProcess, 99);
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
        return 3;
    }

    ResumeThread(pi.hThread);
    if (timeout_sec == 0) {
        printf("Resumed main thread. Polling indefinitely (daemon mode)...\n");
    } else {
        printf("Resumed main thread. Polling for %d seconds...\n", timeout_sec);
    }

    DWORD start = GetTickCount();
    int max_windows = 0;
    char last_win_summary[1024] = {0};
    bool timed_out = false;
    bool graceful_clean_exit = false;
    bool graceful_fallback_kill = false;
    DWORD exit_code = 0;

    while (true) {
        DWORD wait = WaitForSingleObject(pi.hProcess, 500);
        EnumPidCtx wctx;
        ZeroMemory(&wctx, sizeof(wctx));
        wctx.pid = pi.dwProcessId;
        EnumWindows(enum_pid_cb, (LPARAM)&wctx);
        if (wctx.total_windows > max_windows) {
            max_windows = wctx.total_windows;
            strcpy(last_win_summary, wctx.summary);
        }
        if (wait == WAIT_OBJECT_0) {
            GetExitCodeProcess(pi.hProcess, &exit_code);
            break;
        }
        DWORD elapsed = GetTickCount() - start;
        if (timeout_sec > 0 && elapsed >= (DWORD)timeout_sec * 1000) {
            timed_out = true;
            if (_stricmp(exit_mode, "graceful") == 0) {
                printf("Timeout %ds reached; writing graceful_stop.flag (wait %ds)...\n",
                       timeout_sec, graceful_wait_sec);
                FILE* sf = fopen(stop_flag_path, "wb");
                if (sf) {
                    fprintf(sf, "stop\n");
                    fclose(sf);
                }
                DWORD gwait = WaitForSingleObject(pi.hProcess, (DWORD)graceful_wait_sec * 1000);
                if (gwait == WAIT_OBJECT_0) {
                    GetExitCodeProcess(pi.hProcess, &exit_code);
                    graceful_clean_exit = true;
                } else {
                    graceful_fallback_kill = true;
                    printf("Graceful stop timed out after %ds; calling TerminateProcess...\n", graceful_wait_sec);
                    TerminateProcess(pi.hProcess, 0);
                    WaitForSingleObject(pi.hProcess, 3000);
                    exit_code = 0;
                }
            } else {
                printf("Timeout %ds reached (exit-mode=%s); terminating process...\n", timeout_sec, exit_mode);
                TerminateProcess(pi.hProcess, 9);
                WaitForSingleObject(pi.hProcess, 3000);
                exit_code = 9;
            }
            break;
        }
    }

    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);

    printf("Finished: timed_out=%s exit_mode=%s graceful_clean_exit=%s graceful_fallback_kill=%s exit_code=0x%08lX max_os_windows=%d (%s)\n",
           timed_out ? "true" : "false",
           exit_mode,
           graceful_clean_exit ? "true" : "false",
           graceful_fallback_kill ? "true" : "false",
           (unsigned long)exit_code, max_windows,
           last_win_summary[0] ? last_win_summary : "none");
    printf("Log:    %s\n", log_path);
    printf("Report: %s\n", report_path);
    return 0;
}
