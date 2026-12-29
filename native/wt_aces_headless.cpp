#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0601
#endif
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <psapi.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

namespace {

#include "rva_263_0_47.h"

static uintptr_t g_base = 0;
static CRITICAL_SECTION g_log_cs;
static FILE* g_log_file = NULL;
static char g_runtime_dir[MAX_PATH] = {0};
static char g_user_dir[MAX_PATH] = {0};
static char g_game_logs_dir[MAX_PATH] = {0};
static char g_cache_dir[MAX_PATH] = {0};
static char g_report_path[MAX_PATH] = {0};
static char g_metrics_path[MAX_PATH] = {0};
static char g_graceful_stop_flag_path[MAX_PATH] = {0};
static char g_control_cmd_path[MAX_PATH] = {0};
static char g_live_state_path[MAX_PATH] = {0};
static volatile LONG g_kicks_issued = 0;
static char g_mission_desc_path[MAX_PATH] = {0};
static char g_mission_override_path[MAX_PATH] = {0};
static char g_mission_override_base[128] = {0};
static char g_mission_path_requested[MAX_PATH] = {0};
static char g_mission_path_resolved[MAX_PATH] = {0};
static volatile LONG g_mission_path_redirects = 0;

enum RunRole {
    ROLE_OFFLINE = 0,
    ROLE_HOST    = 1,
    ROLE_PEER    = 2,
    ROLE_LOBBY   = 3
};
static RunRole g_role = ROLE_OFFLINE;
static bool g_windowed_mode = false;
static char g_role_name[32] = "offline";
static char g_lobby_server_ip[64] = "127.0.0.1";
static uint16_t g_pubcfg_port = 43173;
static char g_vanilla_dir[MAX_PATH] = {0};
static char g_ca_bundle_path[MAX_PATH] = {0};
static char g_rsa_der_path[MAX_PATH] = {0};
static char g_rsa_pem_path[MAX_PATH] = {0};
static volatile LONG g_dns_redirects = 0;
static volatile LONG g_lobby_vrom_redirects = 0;
static volatile LONG g_ca_bundle_redirects = 0;
static volatile LONG g_config_blk_redirects = 0;
static volatile LONG g_rsa_der_patched = 0;
static volatile LONG g_rsa_pem_patched = 0;
typedef int (WSAAPI *GetAddrInfoFn)(PCSTR, PCSTR, const ADDRINFOA*, PADDRINFOA*);
static GetAddrInfoFn g_orig_getaddrinfo = NULL;
typedef int (WSAAPI *ConnectFn)(SOCKET, const struct sockaddr*, int);
static ConnectFn g_orig_connect = NULL;
typedef struct hostent* (WSAAPI *GetHostByNameFn)(const char*);
static GetHostByNameFn g_orig_gethostbyname = NULL;
static volatile LONG g_tcp_connect_redirects = 0;
typedef HINSTANCE (WINAPI *ShellExecuteAFn)(HWND, LPCSTR, LPCSTR, LPCSTR, LPCSTR, INT);
typedef HINSTANCE (WINAPI *ShellExecuteWFn)(HWND, LPCWSTR, LPCWSTR, LPCWSTR, LPCWSTR, INT);
static ShellExecuteAFn g_orig_shell_exec_a = NULL;
static ShellExecuteWFn g_orig_shell_exec_w = NULL;
static char g_bind_ip[64] = "0.0.0.0";
static char g_connect_ip[64] = "127.0.0.1";
static uint16_t g_port = 20010;
static uint64_t g_session_id = 123456ULL;
static uint8_t  g_room_key[16] = {0};
static int64_t  g_user_id = -1;
static char     g_nick[65] = {0};
static volatile LONG g_host_params_patched = 0;
static volatile LONG g_peer_connect_called = 0;
static volatile LONG g_peer_connect_result = 0;
static volatile LONG g_host_conn_accepted = 0;
static volatile LONG g_host_join_replies_sent = 0;
static volatile LONG g_peer_host_conn_ok = 0;
static volatile LONG g_host_mp_state_promoted = 0;
static float g_drive_throttle = 0.0f;
static float g_drive_steer = 0.0f;
static float g_drive_delay_sec = 3.0f;
static float g_drive_duration_sec = 10.0f;
static DWORD g_drive_start_tick = 0;
static volatile LONG g_drive_started_logged = 0;
static volatile LONG g_drive_ended_logged = 0;
static volatile LONG64 g_drive_ticks_injected = 0;
static volatile LONG64 g_ground_ctrl_tx = 0;
static volatile LONG64 g_ground_mpi_b08b_rx = 0;
static volatile LONG64 g_ground_mpi_b08c_rx = 0;
static volatile LONG64 g_ground_mpi_b0a3_rx = 0;
static volatile LONG64 g_ground_sync_tx = 0;
static volatile LONG64 g_ground_sync_rx = 0;
static volatile LONG64 g_landmesh_null_guarded = 0;
static volatile LONG64 g_draw_skipped_loading = 0;
static volatile LONG   g_draw_resumed_logged = 0;
static float g_fire_delay_sec = -1.0f;
static float g_fire_duration_sec = 1.0f;
static bool  g_has_aim_target = false;
static float g_aim_target[3] = {0.0f, 0.0f, 0.0f};
static volatile LONG   g_fire_started_logged = 0;
static volatile LONG   g_fire_ended_logged = 0;
static volatile LONG   g_fire_ct_logged = 0;
static volatile LONG64 g_fire_ticks_injected = 0;
static volatile LONG64 g_dm_part_changed_events = 0;
static volatile LONG64 g_gm_on_hit_events = 0;
static volatile LONG64 g_fire_mpi_rx = 0;
static volatile LONG   g_host_weap_dumped = 0;
static void* g_host_unit_role_inited_ptr[64] = {0};
static void* g_host_unit_dmode_inited_ptr[64] = {0};
static bool g_respawn_mode = false;
static char g_econ_url[512] = {0};
static uint8_t g_pid_econ_sent[64] = {0};
static uint8_t g_pid_army[64] = {0};
struct PendingVehicleChange {
    bool pending;
    uint16_t conn_id;
    uint32_t crew_id;
    int32_t resp_base_id;
    char vehicle[96];
    char preset[96];
    char skin[96];
    uint8_t bullets_raw[512];
    uint32_t bullets_bits;
};
static PendingVehicleChange g_pid_veh_req[64];
static uint8_t g_pid_leave_req[64] = {0};
static uint32_t g_pid_last_pstate[64] = {0};
static volatile LONG g_respawn_rx_logged = 0;
static volatile LONG g_actor_vtbl_hooked = 0;
static void* volatile g_cur_gctrl_unit = NULL;

struct TrackedUnitSummary {
    bool valid;
    uint32_t pid;
    uint8_t army;
    int64_t uid;
    char nick[65];
    char unit_name[64];
    uint16_t u_uid;
    float first_mt;
    float first_pos[3];
    float last_mt;
    float last_pos[3];
    float last_fwd[3];
    LONG sample_count;
    uint32_t last_flags;
    uint32_t dm_total_parts;
    uint32_t dm_damaged_parts;
    uint32_t dm_destroyed_parts;
    uint32_t spawns;
    uint32_t deaths;
    uint32_t shots_fired;
    uint8_t  prev_alive;
    uint8_t  units_used_count;
    char     units_used[8][64];
    char dm_damaged_summary[2048];
};
static const int MAX_TRACKED_UNITS = 32;
static CRITICAL_SECTION g_track_cs;
static TrackedUnitSummary g_tracked_units[MAX_TRACKED_UNITS];
static CRITICAL_SECTION g_host_mp_cs;
static int16_t g_conn_to_pid[64];
static uint8_t g_conn_active[64];
static int64_t g_pid_uid[64];
static int32_t g_pid_conn_id[64];
static uint8_t g_pid_active[64];
static uint8_t g_pid_cleaned[64];
static DWORD g_pid_disconnect_tick[64];
static int g_disconnect_cleanup_ms = 5000;
static volatile LONG g_disconnect_cleanups = 0;
static volatile LONG g_reconnect_reuses = 0;
static volatile LONG g_peer_host_lost_stop = 0;
static int g_exit_on_settle_ms = -1;
static volatile LONG g_mission_end_finally_calls = 0;
static volatile LONG g_mp_win_or_fail_calls = 0;
static volatile LONG g_mp_win_or_fail_is_fail = -1;
static volatile LONG g_settled_mission_status = 0;
static volatile DWORD g_settle_tick = 0;
static float g_settle_mt = 0.0f;
static volatile LONG g_settled_auto_exit = 0;
static int g_last_mission_status = 0;
static int g_last_t1_tickets = -1;
static int g_last_t2_tickets = -1;
static int g_last_time_limit_sec = -1;
static volatile LONG g_mp_game_over_suppressed = 0;
static volatile LONG g_mp_result_broadcasts = 0;
static volatile LONG g_mp_result_team1_win  = -1;
static volatile LONG g_mp_result_team2_win  = -1;
typedef void (__fastcall *SetQuitToDebriefingFn)(void* app, uint8_t quit, const char* reason, uint8_t force);
typedef void (__fastcall *MPlayerSetTeamFn)(void* player, uint8_t team, const char* from);
typedef void* (__fastcall *StdMemAllocFn)(void* self, size_t size);
typedef void* (__fastcall *CaParamsCtorFn)(void* params);
typedef void (__fastcall *CaParamsDtorFn)(void* params);
typedef uint8_t (__fastcall *CaParamsEqFn)(const void* a, const void* b);
struct DagorBitStream;
typedef uint8_t (__fastcall *DeserializeBulletsFn)(DagorBitStream* bs, void* bullets_vec);
typedef uint32_t (__fastcall *NameMapHashFn)(const char* s, size_t len);
typedef int32_t (__fastcall *NameMapAddFn)(void* nm, const char* s, size_t len, uint32_t hash);
typedef uint8_t (__fastcall *UnitChangeUnitFn)(void* unit, const void* params, uint8_t sync);
typedef void (__fastcall *UnitChangeAsyncFn)(void* unit, int* out_err, uint8_t async_flag);
typedef uint16_t (__fastcall *GetUnitTypeByNameFn)(const char* name, const char* subdir, uint8_t use_subdir);
static GetUnitTypeByNameFn g_orig_get_unit_type_by_name = NULL;
static SetQuitToDebriefingFn g_orig_set_quit_to_debriefing = NULL;
static volatile LONG g_quit_to_debriefing_suppressed = 0;
static volatile LONG g_quit_to_debriefing_passed = 0;

struct DisconnectEvent {
    char wall_utc[32];
    DWORD uptime_ms;
    float mission_time;
    uint32_t conn_id;
    int32_t pid;
    uint8_t reason_code;
    char reason_name[40];
};
static const int MAX_DISCONNECT_EVENTS = 64;
static DisconnectEvent g_disconnect_events[MAX_DISCONNECT_EVENTS];
static volatile LONG g_disconnect_event_count = 0;
static volatile LONG g_graceful_stop_triggered = 0;
static volatile LONG g_metrics_samples_written = 0;
static DWORD g_metrics_interval_ms = 5000;
static int g_tick_hz = 0;
static HANDLE g_pace_timer = NULL;
static LARGE_INTEGER g_qpc_freq = {{0, 0}};
static LONGLONG g_pace_next_qpc = 0;
static LONG64 g_prev_metrics_act_ticks = 0;
static ULONGLONG g_prev_metrics_wall_ms = 0;
static ULONGLONG g_prev_cpu_time_100ns = 0;
static ULONGLONG g_prev_wall_ms = 0;
static DWORD g_num_processors = 1;
static CRITICAL_SECTION g_metrics_cs;
static uint8_t g_mis_binblk[16384];
static size_t  g_mis_binblk_len = 0;
static uint8_t g_empty_binblk[1024];
static size_t  g_empty_binblk_len = 0;

static bool is_headless_mission_or_mp() {
    if (g_role == ROLE_LOBBY) return false;
    return g_mission_desc_path[0] != '\0' || g_role != ROLE_OFFLINE;
}

struct TimeSample {
    DWORD uptime_ms;
    LONG64 act_ticks;
    float mission_time;
};

static const int MAX_TIME_SAMPLES = 4096;
static TimeSample g_time_samples[MAX_TIME_SAMPLES];
static volatile LONG g_time_sample_count = 0;
static DWORD g_last_sample_tick = 0;
static DWORD g_last_act_log_tick = 0;
static volatile LONG g_startscreen_suppressed = 0;
static volatile LONG g_quit_suppressed = 0;
static volatile LONG g_loading_wait_dismissed = 0;
static volatile LONG g_mission_launch_once = 0;
static volatile LONG g_mission_launch_triggered = 0;
static volatile LONG g_mission_time_has_first = 0;
static float g_mission_time_first = 0.0f;
static float g_mission_time_last = 0.0f;

static volatile LONG64 g_slot_hits[D3DI_SLOT_COUNT];
static volatile LONG   g_last_slots[16];
static volatile LONG   g_last_slot_idx = -1;
static volatile LONG64 g_next_handle = 0x100;
static volatile LONG64 g_act_scene_ticks = 0;
static volatile LONG   g_quit_game_calls = 0;
static volatile uintptr_t g_last_quit_caller_rva = 0;
static volatile LONG   g_init_driver_called = 0;
static volatile LONG   g_init_video_called = 0;
static volatile LONG64 g_select_driver_calls = 0;
static volatile LONG   g_win_init_blocked = 0;
static volatile LONG   g_splash_blocked = 0;
static volatile LONG   g_cwnd_blocked = 0;
static volatile LONG   g_msgbox_blocked = 0;
static volatile LONG   g_cf_fail_logs = 0;
static volatile LONG   g_redir_logs = 0;
static volatile LONG   g_exception_count = 0;
static volatile DWORD  g_last_exc_code = 0;
static volatile uintptr_t g_last_exc_rva = 0;

static HANDLE g_stop_event = NULL;
static HANDLE g_report_thread = NULL;

typedef void (__fastcall *ActSceneFn)(void* self, float dt);
typedef void (__fastcall *PropsFlushFullFn)(int32_t conn_id, uint8_t is_replay);
typedef uint8_t (__fastcall *EcsQueryCbFn)(void* ctx, void* qv);
typedef void (__fastcall *EcsPerformQueryFn)(void* emgr, uint32_t qid, void* functor, void* user);
typedef void (__fastcall *QuitGameFn)(uint8_t restart, const char* reason);
typedef void (__fastcall *GuiLoadSceneFn)(void* gui_scene, const char* scene_name);
typedef void (__fastcall *DoEnterStartLogosFn)(void* aces_app);
typedef void* (__fastcall *DataBlockCtorEmptyFn)(void* blk);
typedef void* (__fastcall *DataBlockCtorFileFn)(void* blk, const char* fname, void* alloc);
typedef void (__fastcall *DataBlockDtorFn)(void* blk);
typedef uint8_t (__fastcall *DblkSaveBinaryFileFn)(const void* blk, const char* fname);
typedef void (__fastcall *SelectMissionFn)(const void* misBlk, int copyFlag);
typedef void (__fastcall *SelectTrainingMissionFn)(const void* misBlk);
typedef void* (__fastcall *SessionParamsCtorFn)(void* params);
typedef void (__fastcall *SessionParamsDumpFn)(uint8_t* params, const char* tag);
struct ByteSlice {
    const void* data;
    uint64_t len;
};

struct DagorBitStream {
    uint32_t bits_used;
    uint32_t alloc_bits;
    uint32_t read_offset;
    uint32_t pad0;
    uint8_t* data;
    void* alloc;
};

typedef uint8_t (__fastcall *ConnectToHostFn)(void* aces_app, void* params);
typedef uint8_t (__fastcall *NetObserverOnPacketFn)(void* observer, uint8_t* pkt);
typedef void (__fastcall *PeerOnConnectedFn)(void* mp, uint32_t conn_id);
typedef void (__fastcall *MpOnDisconnectedFn)(void* mp, uint32_t conn_id, uint8_t reason);
typedef void (__fastcall *EnetDriverStopFn)(void* drv, uint32_t timeout_ms);
typedef void (__fastcall *MPlayerSetConnIdFn)(void* player, const void* sys_addr, uint16_t conn_id);
typedef void (__fastcall *BitStreamWriteBitsFn)(DagorBitStream* bs, const void* src, uint32_t num_bits);
typedef void (__fastcall *WriteCompressedBlobFn)(DagorBitStream* bs, const ByteSlice* slice);
typedef uint8_t (__fastcall *EnetDriverSendFn)(void* drv, const ByteSlice* slice, uint8_t prio, uint8_t rel, uint8_t ch, uint16_t conn_id, uint8_t broadcast, uint32_t timeout);
typedef void (__fastcall *OnHostConnOkFn)(void* self);
typedef void (__fastcall *MpVarOnChangeFn)(void* mpvar, void* owner, const void* new_val);
typedef uint8_t (__fastcall *MPlayerSetStateFn)(void* player, uint8_t new_state);
typedef void (__fastcall *UnitSetDelayedFn)(void* unit, uint8_t delayed);
typedef void (__fastcall *UnitInitRoleFn)(void* unit_net_obj);
typedef void (__fastcall *GmSetDamageModeFn)(void* unit, int32_t mode, uint8_t send_net);
typedef void (__fastcall *DoStartFlightFn)();
typedef float (__fastcall *GetMissionTimeFn)();
typedef void (__fastcall *GroundUpdateControlsFn)(void* unit, float dt);
typedef uint8_t (__fastcall *ActorGetCtrlIdFn)(void* actor);
typedef void (__fastcall *SendGroundControlsFn)(uint8_t dest, void* unit, uint8_t ctrl_id, void* bs);
typedef void (__fastcall *GroundDispatchMpiFn)(void* unit, void* msg);
typedef void (__fastcall *SendGroundModelsDataFn)(void* player, uint8_t flag, void* list);
typedef void (__fastcall *RecvGroundModelsDataFn)(void* bs);
typedef void (__fastcall *LandMeshSetBiomeVarsFn)(void* self);
typedef void (__fastcall *WorldRendererRenderFn)(void* self);
typedef void (__fastcall *OnPartDmStateChangedFn)(void* unit, int part_id, int prev_state, int new_state);
typedef void (__fastcall *DoPartDmGmOnHitFn)(uint64_t a1, uint64_t a2, uint64_t a3, uint64_t a4,
                                               uint64_t a5, uint64_t a6, uint64_t a7, uint64_t a8);
typedef const char* (__fastcall *DasGetPartNameFn)(const void* dm_data, int part_id);
typedef void (__fastcall *MissionEndFinallyFn)(void* mission, int status_arg, float debriefing_timer);
typedef void (__fastcall *MpOnWinOrFailFn)(void* mp, uint8_t is_fail);
typedef void (__fastcall *DeclMissionOnFlightStartFn)(void* decl_mission);
typedef void (__fastcall *MpGameOverFn)(void* decl_mission, int result_arg);

static ActSceneFn g_orig_act_scene = NULL;
static QuitGameFn g_orig_quit_game = NULL;
static GuiLoadSceneFn g_orig_gui_load_scene = NULL;
static DoEnterStartLogosFn g_orig_do_enter_start_logos = NULL;
static SessionParamsDumpFn g_orig_session_params_dump = NULL;
static NetObserverOnPacketFn g_orig_net_observer_on_packet = NULL;
static OnHostConnOkFn g_orig_on_host_conn_ok = NULL;
static GroundUpdateControlsFn g_orig_ground_update_controls = NULL;
static ActorGetCtrlIdFn g_orig_actor_get_ctrl_id = NULL;
static SendGroundControlsFn g_orig_send_ground_controls = NULL;
static GroundDispatchMpiFn g_orig_ground_dispatch_mpi = NULL;
static SendGroundModelsDataFn g_orig_send_ground_models_data = NULL;
static RecvGroundModelsDataFn g_orig_recv_ground_models_data = NULL;
static LandMeshSetBiomeVarsFn g_orig_landmesh_set_biome_vars = NULL;
static WorldRendererRenderFn g_orig_world_renderer_render = NULL;
static OnPartDmStateChangedFn g_orig_on_part_dm_state_changed = NULL;
static DoPartDmGmOnHitFn g_orig_do_part_dm_gm_on_hit = NULL;
static MissionEndFinallyFn g_orig_mission_end_finally = NULL;
static MpOnWinOrFailFn g_orig_mp_on_win_or_fail = NULL;
static MpGameOverFn g_orig_mp_game_over = NULL;
typedef uint8_t (__fastcall *IsUnitHasTagFn)(const char* unit_name, const char* tag);
static IsUnitHasTagFn g_orig_is_unit_has_tag = NULL;
static volatile LONG g_unit_tag_fallback_logs = 0;
static uint8_t* g_trampoline_mem = NULL;

typedef HWND (WINAPI *CreateWindowExAFn)(DWORD, LPCSTR, LPCSTR, DWORD, int, int, int, int, HWND, HMENU, HINSTANCE, LPVOID);
typedef HWND (WINAPI *CreateWindowExWFn)(DWORD, LPCWSTR, LPCWSTR, DWORD, int, int, int, int, HWND, HMENU, HINSTANCE, LPVOID);
typedef HANDLE (WINAPI *CreateFileAFn)(LPCSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
typedef HANDLE (WINAPI *CreateFileWFn)(LPCWSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
typedef DWORD (WINAPI *GetFileAttributesWFn)(LPCWSTR);
typedef BOOL (WINAPI *GetFileAttributesExWFn)(LPCWSTR, GET_FILEEX_INFO_LEVELS, LPVOID);
typedef BOOL (WINAPI *GetClientRectFn)(HWND, LPRECT);
typedef HANDLE (WINAPI *OpenMutexAFn)(DWORD, BOOL, LPCSTR);
typedef HANDLE (WINAPI *CreateMutexAFn)(LPSECURITY_ATTRIBUTES, BOOL, LPCSTR);
static CreateWindowExAFn g_orig_cwndA = NULL;
static CreateWindowExWFn g_orig_cwndW = NULL;
static CreateFileAFn g_orig_cfA = NULL;
static CreateFileWFn g_orig_cfW = NULL;
static GetFileAttributesWFn g_orig_gfaW = NULL;
static GetFileAttributesExWFn g_orig_gfaExW = NULL;
static GetClientRectFn g_orig_get_client_rect = NULL;
static OpenMutexAFn g_orig_open_mutexA = NULL;
static CreateMutexAFn g_orig_create_mutexA = NULL;

static void log_msg(const char* fmt, ...) {
    EnterCriticalSection(&g_log_cs);
    if (g_log_file) {
        DWORD ms = GetTickCount();
        fprintf(g_log_file, "[%8lu] ", (unsigned long)ms);
        va_list ap;
        va_start(ap, fmt);
        vfprintf(g_log_file, fmt, ap);
        va_end(ap);
        fputc('\n', g_log_file);
        fflush(g_log_file);
    }
    LeaveCriticalSection(&g_log_cs);
}

static bool write_abs_jump(void* target_addr, const void* detour_addr) {
    DWORD old_prot = 0;
    if (!VirtualProtect(target_addr, 14, PAGE_EXECUTE_READWRITE, &old_prot)) {
        return false;
    }
    uint8_t* p = (uint8_t*)target_addr;
    p[0] = 0xFF;
    p[1] = 0x25;
    p[2] = 0x00;
    p[3] = 0x00;
    p[4] = 0x00;
    p[5] = 0x00;
    uint64_t addr = (uint64_t)(uintptr_t)detour_addr;
    memcpy(p + 6, &addr, 8);
    DWORD dummy = 0;
    VirtualProtect(target_addr, 14, old_prot, &dummy);
    FlushInstructionCache(GetCurrentProcess(), target_addr, 14);
    return true;
}

static bool check_prologue(uintptr_t rva, const uint8_t* expected, size_t len) {
    const uint8_t* p = (const uint8_t*)(g_base + rva);
    if (memcmp(p, expected, len) == 0) return true;
    log_msg("PROLOGUE MISMATCH at RVA 0x%llX", (unsigned long long)rva);
    return false;
}

static bool patch_iat_entry(const char* dll_name, const char* func_name, void* new_fn, void** out_orig = NULL) {
    IMAGE_DOS_HEADER* dos = (IMAGE_DOS_HEADER*)g_base;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return false;
    IMAGE_NT_HEADERS64* nt = (IMAGE_NT_HEADERS64*)(g_base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return false;
    IMAGE_DATA_DIRECTORY imp_dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!imp_dir.VirtualAddress || !imp_dir.Size) return false;

    IMAGE_IMPORT_DESCRIPTOR* desc = (IMAGE_IMPORT_DESCRIPTOR*)(g_base + imp_dir.VirtualAddress);
    for (; desc->Name; ++desc) {
        const char* mod_name = (const char*)(g_base + desc->Name);
        if (_stricmp(mod_name, dll_name) != 0) continue;
        IMAGE_THUNK_DATA64* oft = (IMAGE_THUNK_DATA64*)(g_base + (desc->OriginalFirstThunk ? desc->OriginalFirstThunk : desc->FirstThunk));
        IMAGE_THUNK_DATA64* ft  = (IMAGE_THUNK_DATA64*)(g_base + desc->FirstThunk);
        for (; oft->u1.AddressOfData; ++oft, ++ft) {
            if (IMAGE_SNAP_BY_ORDINAL64(oft->u1.Ordinal)) continue;
            IMAGE_IMPORT_BY_NAME* ibn = (IMAGE_IMPORT_BY_NAME*)(g_base + oft->u1.AddressOfData);
            if (strcmp((const char*)ibn->Name, func_name) == 0) {
                DWORD oldp = 0;
                if (VirtualProtect(&ft->u1.Function, sizeof(ULONGLONG), PAGE_READWRITE, &oldp)) {
                    if (out_orig) *out_orig = (void*)(uintptr_t)ft->u1.Function;
                    ft->u1.Function = (ULONGLONG)(uintptr_t)new_fn;
                    VirtualProtect(&ft->u1.Function, sizeof(ULONGLONG), oldp, &oldp);
                    log_msg("IAT hooked %s!%s", dll_name, func_name);
                    return true;
                }
            }
        }
    }
    return false;
}

static bool patch_iat_ordinal(const char* dll_name, uint16_t ordinal, const char* label, void* new_fn, void** out_orig = NULL) {
    IMAGE_DOS_HEADER* dos = (IMAGE_DOS_HEADER*)g_base;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return false;
    IMAGE_NT_HEADERS64* nt = (IMAGE_NT_HEADERS64*)(g_base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return false;
    IMAGE_DATA_DIRECTORY imp_dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!imp_dir.VirtualAddress || !imp_dir.Size) return false;

    IMAGE_IMPORT_DESCRIPTOR* desc = (IMAGE_IMPORT_DESCRIPTOR*)(g_base + imp_dir.VirtualAddress);
    for (; desc->Name; ++desc) {
        const char* mod_name = (const char*)(g_base + desc->Name);
        if (_stricmp(mod_name, dll_name) != 0) continue;
        IMAGE_THUNK_DATA64* oft = (IMAGE_THUNK_DATA64*)(g_base + (desc->OriginalFirstThunk ? desc->OriginalFirstThunk : desc->FirstThunk));
        IMAGE_THUNK_DATA64* ft  = (IMAGE_THUNK_DATA64*)(g_base + desc->FirstThunk);
        for (; oft->u1.AddressOfData; ++oft, ++ft) {
            if (!IMAGE_SNAP_BY_ORDINAL64(oft->u1.Ordinal)) continue;
            if (IMAGE_ORDINAL64(oft->u1.Ordinal) != ordinal) continue;
            DWORD oldp = 0;
            if (VirtualProtect(&ft->u1.Function, sizeof(ULONGLONG), PAGE_READWRITE, &oldp)) {
                if (out_orig) *out_orig = (void*)(uintptr_t)ft->u1.Function;
                ft->u1.Function = (ULONGLONG)(uintptr_t)new_fn;
                VirtualProtect(&ft->u1.Function, sizeof(ULONGLONG), oldp, &oldp);
                log_msg("IAT hooked %s!%s (ord=%u)", dll_name, label, (unsigned)ordinal);
                return true;
            }
        }
    }
    return false;
}

// ============================================================================
// Minimal Dagor Stub Objects: BaseTexture & Sbuffer
// ============================================================================

struct TextureInfo {
    uint16_t w;
    uint16_t h;
    uint16_t d;
    uint16_t a;
    uint8_t  mipLevels;
    uint8_t  type;
    uint16_t pad;
    uint32_t cflg;
};

static uint8_t* get_scratch_buf() {
    static uint8_t* volatile s_buf = NULL;
    uint8_t* p = s_buf;
    if (!p) {
        uint8_t* mem = (uint8_t*)VirtualAlloc(NULL, 128u * 1024u * 1024u, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        if (InterlockedCompareExchangePointer((PVOID*)&s_buf, mem, NULL) != NULL) {
            if (mem) VirtualFree(mem, 0, MEM_RELEASE);
        }
        p = s_buf;
    }
    return p;
}

static void* g_stub_tex_vtable[48];
static void* g_stub_buf_vtable[48];

struct StubTex {
    void** vptr;
    int32_t type;
    uint16_t w, h, d, levels;
    uint32_t flags;
    uint32_t tid;
    char name[64];
};

struct StubBuf {
    void** vptr;
    uint32_t byte_size;
    uint32_t elem_size;
    uint32_t num_elems;
    uint32_t flags;
    uint8_t* data;
    char name[64];
};

static intptr_t __fastcall vt_ret_one(void* self) { return 1; }

static void __fastcall tex_destroy(StubTex* self) {
    if (self) free(self);
}
static int __fastcall tex_restype(StubTex* self) {
    return self ? self->type : 0;
}
static int __fastcall tex_ressize(StubTex* self) {
    return self ? 1024 : 0;
}
static const char* __fastcall tex_getname(StubTex* self) {
    return (self && self->name[0]) ? self->name : "stub_tex";
}
static void __fastcall tex_setname(StubTex* self, const char* name) {
    if (self && name) {
        strncpy(self->name, name, sizeof(self->name) - 1);
        self->name[sizeof(self->name) - 1] = '\0';
    }
}
static int __fastcall tex_getinfo(StubTex* self, TextureInfo* ti, int level) {
    if (!ti) return 0;
    memset(ti, 0, sizeof(*ti));
    if (self) {
        uint16_t lw = self->w >> (level > 0 ? level : 0);
        uint16_t lh = self->h >> (level > 0 ? level : 0);
        uint16_t ld = self->d >> (level > 0 ? level : 0);
        ti->w = lw ? lw : 1;
        ti->h = lh ? lh : 1;
        ti->d = ld ? ld : 1;
        ti->a = 1;
        ti->mipLevels = self->levels ? (uint8_t)self->levels : 1;
        ti->type = (uint8_t)self->type;
        ti->cflg = self->flags;
    } else {
        ti->w = 64; ti->h = 64; ti->d = 1; ti->a = 1; ti->mipLevels = 1;
    }
    return 1;
}
static int __fastcall tex_level_count(StubTex* self) {
    return (self && self->levels) ? (int)self->levels : 1;
}
static StubTex* make_stub_tex(int type, int w, int h, int d, int levels, uint32_t flags, const char* name);

static StubTex* __fastcall tex_make_tmp_copy(StubTex* self, int w, int h, int d, int levels) {
    return make_stub_tex(self ? self->type : 0,
                         w > 0 ? w : (self ? self->w : 64),
                         h > 0 ? h : (self ? self->h : 64),
                         d > 0 ? d : (self ? self->d : 1),
                         levels > 0 ? levels : (self ? self->levels : 1),
                         self ? self->flags : 0,
                         self ? self->name : "tmp_tex");
}
static void __fastcall tex_settid(StubTex* self, uint32_t tid) {
    if (self) self->tid = tid;
}
static uint32_t* __fastcall tex_gettid(StubTex* self, uint32_t* out) {
    if (out) *out = self ? self->tid : 0u;
    return out;
}
static void calc_mip_dim(StubTex* self, int level, uint32_t* out_w, uint32_t* out_h) {
    uint32_t shift = (level > 0 && level < 16) ? (uint32_t)level : 0u;
    uint32_t lw = (self && self->w) ? ((uint32_t)self->w >> shift) : 64u;
    uint32_t lh = (self && self->h) ? ((uint32_t)self->h >> shift) : 64u;
    if (lw == 0) lw = 1;
    if (lh == 0) lh = 1;
    if (out_w) *out_w = lw;
    if (out_h) *out_h = lh;
}
static int __fastcall tex_lockimg_face(StubTex* self, void** p, int* stride, int face, int level, unsigned flags) {
    uint32_t lw = 64, lh = 64;
    calc_mip_dim(self, level, &lw, &lh);
    if (p) *p = get_scratch_buf();
    if (stride) *stride = (int)(lw * 4u);
    return 1;
}
static int __fastcall tex_lockimg(StubTex* self, void** p, int* stride, int level, unsigned flags) {
    uint32_t lw = 64, lh = 64;
    calc_mip_dim(self, level, &lw, &lh);
    if (p) *p = get_scratch_buf();
    if (stride) *stride = (int)(lw * 4u);
    return 1;
}
static int __fastcall tex_lockbox(StubTex* self, void** p, int* row_pitch, int* slice_pitch, int level, unsigned flags) {
    uint32_t lw = 64, lh = 64;
    calc_mip_dim(self, level, &lw, &lh);
    if (p) *p = get_scratch_buf();
    if (row_pitch) *row_pitch = (int)(lw * 4u);
    if (slice_pitch) *slice_pitch = (int)(lw * lh * 4u);
    return 1;
}

static void __fastcall buf_destroy(StubBuf* self) {
    if (self) {
        if (self->data) free(self->data);
        free(self);
    }
}
static int __fastcall buf_restype(StubBuf* self) { return 5; }
static int __fastcall buf_ressize(StubBuf* self) { return self ? (int)self->byte_size : 0; }
static const char* __fastcall buf_getname(StubBuf* self) { return (self && self->name[0]) ? self->name : "stub_buf"; }
static void __fastcall buf_setname(StubBuf* self, const char* name) {
    if (self && name) {
        strncpy(self->name, name, sizeof(self->name) - 1);
        self->name[sizeof(self->name) - 1] = '\0';
    }
}
static int __fastcall buf_lock(StubBuf* self, unsigned ofs, unsigned sz, void** p, int flags) {
    if (!self) return 0;
    if (!self->data) {
        uint32_t alloc_sz = self->byte_size ? self->byte_size : 4096;
        if (alloc_sz > 16 * 1024 * 1024) alloc_sz = 16 * 1024 * 1024;
        self->data = (uint8_t*)calloc(1, alloc_sz);
    }
    if (p) {
        if (ofs < self->byte_size && self->data) *p = self->data + ofs;
        else *p = get_scratch_buf();
    }
    return 1;
}
static int __fastcall buf_getflags(StubBuf* self) { return self ? (int)self->flags : 0; }
static int __fastcall buf_getelemsize(StubBuf* self) { return self ? (int)self->elem_size : 4; }
static int __fastcall buf_getnumelems(StubBuf* self) { return self ? (int)self->num_elems : 0; }

static void init_stub_vtables() {
    for (int i = 0; i < 48; ++i) {
        g_stub_tex_vtable[i] = (void*)&vt_ret_one;
        g_stub_buf_vtable[i] = (void*)&vt_ret_one;
    }
    g_stub_tex_vtable[0]  = (void*)&tex_destroy;
    g_stub_tex_vtable[1]  = (void*)&tex_restype;
    g_stub_tex_vtable[2]  = (void*)&tex_ressize;
    g_stub_tex_vtable[3]  = (void*)&tex_getname;
    g_stub_tex_vtable[4]  = (void*)&tex_setname;
    g_stub_tex_vtable[5]  = (void*)&tex_setname;
    g_stub_tex_vtable[6]  = (void*)&vt_ret_one;
    g_stub_tex_vtable[8]  = (void*)&vt_ret_one; // generateMips (1-arg this-only)
    g_stub_tex_vtable[10] = (void*)&tex_level_count;
    g_stub_tex_vtable[14] = (void*)&tex_settid;
    g_stub_tex_vtable[15] = (void*)&tex_gettid;
    g_stub_tex_vtable[16] = (void*)&tex_lockimg_face;
    g_stub_tex_vtable[17] = (void*)&tex_lockimg;
    g_stub_tex_vtable[18] = (void*)&vt_ret_one; // unlockimg
    g_stub_tex_vtable[19] = (void*)&tex_lockbox;
    g_stub_tex_vtable[20] = (void*)&vt_ret_one; // unlockbox
    g_stub_tex_vtable[21] = (void*)&tex_getinfo;
    g_stub_tex_vtable[23] = (void*)&tex_make_tmp_copy;

    g_stub_buf_vtable[0]  = (void*)&buf_destroy;
    g_stub_buf_vtable[1]  = (void*)&buf_restype;
    g_stub_buf_vtable[2]  = (void*)&buf_ressize;
    g_stub_buf_vtable[3]  = (void*)&buf_getname;
    g_stub_buf_vtable[4]  = (void*)&buf_setname;
    g_stub_buf_vtable[5]  = (void*)&buf_setname;
    g_stub_buf_vtable[6]  = (void*)&vt_ret_one; // preload
    g_stub_buf_vtable[7]  = (void*)&vt_ret_one; // setReloadCallback
    g_stub_buf_vtable[8]  = (void*)&buf_lock;
    g_stub_buf_vtable[9]  = (void*)&vt_ret_one; // unlock
    g_stub_buf_vtable[10] = (void*)&buf_getflags;
    g_stub_buf_vtable[11] = (void*)&buf_getelemsize;
    g_stub_buf_vtable[12] = (void*)&buf_getnumelems;
}

static StubTex* make_stub_tex(int type, int w, int h, int d, int levels, uint32_t flags, const char* name) {
    StubTex* t = (StubTex*)calloc(1, sizeof(StubTex));
    t->vptr = g_stub_tex_vtable;
    t->type = type;
    t->w = (uint16_t)(w > 0 ? w : 64);
    t->h = (uint16_t)(h > 0 ? h : 64);
    t->d = (uint16_t)(d > 0 ? d : 1);
    t->levels = (uint16_t)(levels > 0 ? levels : 1);
    t->flags = flags;
    t->tid = 0u;
    if (name && (uintptr_t)name > 0x10000) {
        strncpy(t->name, name, sizeof(t->name) - 1);
    }
    return t;
}

static StubBuf* make_stub_buf(uint32_t elem_sz, uint32_t num_elems, uint32_t flags, const char* name) {
    StubBuf* b = (StubBuf*)calloc(1, sizeof(StubBuf));
    b->vptr = g_stub_buf_vtable;
    b->elem_size = elem_sz ? elem_sz : 4;
    b->num_elems = num_elems;
    b->byte_size = b->elem_size * (num_elems ? num_elems : 1);
    b->flags = flags;
    if (name && (uintptr_t)name > 0x10000) {
        strncpy(b->name, name, sizeof(b->name) - 1);
    }
    return b;
}

// ============================================================================
// d3di 250-slot dispatcher (strict 4-reg generic + exact-arity creation slots)
// ============================================================================

static void record_slot_hit(int slot, intptr_t a1, intptr_t a2) {
    LONG idx = InterlockedIncrement(&g_last_slot_idx);
    g_last_slots[idx & 15] = slot;
    LONG64 hits = InterlockedIncrement64(&g_slot_hits[slot]);
    if (hits == 1) {
        log_msg("d3di first call: slot=%d (0x%03X) a1=0x%llX a2=0x%llX",
                slot, slot * 8, (unsigned long long)a1, (unsigned long long)a2);
    }
}

alignas(16) static const float g_identity_tm4[16] = {
    1.0f, 0.0f, 0.0f, 0.0f,
    0.0f, 1.0f, 0.0f, 0.0f,
    0.0f, 0.0f, 1.0f, 0.0f,
    0.0f, 0.0f, 0.0f, 1.0f
};

__attribute__((noinline))
static intptr_t dispatch_d3di_slot(int slot, intptr_t a1, intptr_t a2, intptr_t a3, intptr_t a4) {
    record_slot_hit(slot, a1, a2);
    LONG64 hits = g_slot_hits[slot];

    switch (slot) {
        case 0: // get_driver_name
            return (intptr_t)"DirectX 11";
        case 1: // get_driver_version
            return (intptr_t)"1.0";
        case 5: // get_driver_desc
            return (intptr_t)(g_base + RVA_DX11_DESC_TEMPLATE);
        case 6: // driver_command(cmd, p1, p2, p3)
            if ((int)a1 == 0x63) { // DRV3D_COMMAND_GET_VIDEO_MEMORY_BUDGET
                if (a2 > 0x10000) *(uint32_t*)a2 = 4194304u; // 4 GB total KB
                if (a3 > 0x10000) *(uint32_t*)a3 = 3145728u; // 3 GB avail KB
                if (a4 > 0x10000) *(uint32_t*)a4 = 4194304u;
                return 1;
            }
            if ((int)a1 == 0x5E) {
                if (a2 > 0x10000) *(uint64_t*)a2 = 0ULL;
                return 0;
            }
            if (hits <= 32) {
                log_msg("d3d::driver_command cmd=%d p1=0x%llX p2=0x%llX p3=0x%llX",
                        (int)a1, (unsigned long long)a2, (unsigned long long)a3, (unsigned long long)a4);
            }
            return 0;
        case 7: // device_lost(bool* reset)
            return 0;
        case 8: // reset_device
            return 1;
        case 9: // is_inited
            return 1;
        case 10: // is_window_occluded
            return 0;
        case 11: // should_use_compute_for_image_processing
            return 0;
        case 12: // get_texformat_usage
        case 14: // get_texformat_usage (alias)
            return 0xFFFFFFFF;
        case 13: // check_texformat
        case 15:
        case 16:
        case 17: // texformat checks
            return 1;
        case 24: // alias_tex
            return 0;
        case 35: // create_sampler_state
        case 40: // create_program_cs
        case 43: // create_vertex_shader
        case 49: // create_pixel_shader
        case 71: // create_program (alt)
        case 79: // create_vdecl
            return (intptr_t)InterlockedIncrement64(&g_next_handle);
        case 73: // create_vb(size, flags, name)
        case 74: // create_ib(size, flags, name)
            return (intptr_t)make_stub_buf(1, (uint32_t)a1, (uint32_t)a2, (const char*)a3);
        case 82: // get_screen_size / get_target_size
        case 83: // get_render_target_size(int& w, int& h, ...)
        case 152: // get_screen_size(int& w, int& h)
            if (a1 > 0x10000 && a2 > 0x10000) {
                *(int*)a1 = 1280;
                *(int*)a2 = 720;
            }
            return 1;
        case 93: // gettm_cref(int which)
            return (intptr_t)g_identity_tm4;
        case 96: // getglobtm(TMatrix4&)
        case 106: // getglobtm(TMatrix4&) alt
            if (a1 > 0x10000) {
                memcpy((void*)a1, g_identity_tm4, sizeof(g_identity_tm4));
            }
            return 1;
        case 114: // update_screen
            InterlockedIncrement((volatile LONG*)(g_base + RVA_DAGOR_FRAME_NO));
            if (*(volatile int32_t*)(g_base + RVA_TQL_MEM_QUOTA_KB) <= 0) {
                *(volatile int32_t*)(g_base + RVA_TQL_MEM_QUOTA_KB) = 2097152;
            }
            if (g_mission_launch_triggered) {
                uint8_t* lj = *(uint8_t**)(g_base + RVA_LOADING_JOB_PTR);
                if (lj && (lj[0x14] & 1)) {
                    lj[0x15] = 1;
                    MemoryBarrier();
                    lj[0x14] = 0;
                    LONG c = InterlockedIncrement(&g_loading_wait_dismissed);
                    if (c <= 4) {
                        log_msg("Auto-dismissed LoadingJob wait-for-button (#%ld, lj=0x%llX)",
                                c, (unsigned long long)(uintptr_t)lj);
                    }
                }
            }
            return 1;
        default:
            return 1;
    }
}

template <int Slot>
static intptr_t __fastcall StubSlotEntry(intptr_t a1, intptr_t a2, intptr_t a3, intptr_t a4) {
    return dispatch_d3di_slot(Slot, a1, a2, a3, a4);
}

template <size_t N>
static void fill_table_impl(void** table) {
    fill_table_impl<N - 1>(table);
    table[N - 1] = (void*)&StubSlotEntry<(int)(N - 1)>;
}

template <>
void fill_table_impl<0>(void** table) {
    (void)table;
}

// Dedicated exact-arity stubs for 5-6 arg resource creation slots
static StubTex* __fastcall stub_create_tex(void* img, int w, int h, int flg, int levels, const char* stat_name) {
    record_slot_hit(18, (intptr_t)img, (intptr_t)w);
    return make_stub_tex(0, w, h, 1, levels, (uint32_t)flg, stat_name);
}

static StubTex* __fastcall stub_create_cubetex(int size, int flg, int levels, const char* stat_name) {
    record_slot_hit(19, (intptr_t)size, (intptr_t)flg);
    return make_stub_tex(1, size, size, 1, levels, (uint32_t)flg, stat_name);
}

static StubTex* __fastcall stub_create_voltex(int w, int h, int d, int flg, int levels, const char* stat_name) {
    record_slot_hit(20, (intptr_t)w, (intptr_t)h);
    return make_stub_tex(2, w, h, d, levels, (uint32_t)flg, stat_name);
}

static StubTex* __fastcall stub_create_array_tex(int w, int h, int d, int flg, int levels, const char* stat_name) {
    record_slot_hit(21, (intptr_t)w, (intptr_t)h);
    return make_stub_tex(3, w, h, d, levels, (uint32_t)flg, stat_name);
}

static StubTex* __fastcall stub_create_cube_array_tex(int size, int d, int flg, int levels, const char* stat_name) {
    record_slot_hit(22, (intptr_t)size, (intptr_t)d);
    return make_stub_tex(4, size, size, d, levels, (uint32_t)flg, stat_name);
}

static StubTex* __fastcall stub_create_ddsx_tex(void* crd, int flg, int quality_id, int levels, const char* stat_name) {
    record_slot_hit(23, (intptr_t)crd, (intptr_t)flg);
    return make_stub_tex(0, 64, 64, 1, levels > 0 ? levels : 1, (uint32_t)flg, stat_name);
}

static StubTex* __fastcall stub_alloc_ddsx_tex(void* hdr, int flg, int quality_id, int levels, const char* name, const char* stat_name) {
    record_slot_hit(24, (intptr_t)hdr, (intptr_t)flg);
    uint16_t w = 64, h = 64, d = 1;
    uint8_t lv = 1;
    int type = 0;
    if (hdr) {
        const uint8_t* p = (const uint8_t*)hdr;
        uint32_t hflags = 0;
        uint16_t hw = 0, hh = 0, hd = 0;
        memcpy(&hflags, p + 8, sizeof(hflags));
        memcpy(&hw, p + 12, sizeof(hw));
        memcpy(&hh, p + 14, sizeof(hh));
        lv = p[16];
        memcpy(&hd, p + 18, sizeof(hd));
        if (hw > 0) w = hw;
        if (hh > 0) h = hh;
        if (hd > 0) d = hd;
        if (hflags & 0x00000800u) type = 1;
        else if (hflags & 0x00001000u) type = 2;
        else if (hflags & 0x00200000u) type = 3;
    }
    int final_levels = (levels > 0) ? levels : (lv > 0 ? (int)lv : 1);
    return make_stub_tex(type, (int)w, (int)h, (int)d, final_levels, (uint32_t)flg, name ? name : stat_name);
}

static StubTex* __fastcall stub_copy_tex_res_32(StubTex* src, int w, int h, int d, int levels, int p6, int p7) {
    record_slot_hit(32, (intptr_t)src, (intptr_t)w);
    return tex_make_tmp_copy(src, w, h, d, levels);
}

static StubTex* __fastcall stub_copy_tex_res_33(StubTex* src, int w, int h, int d, int levels, int p6, int p7) {
    record_slot_hit(33, (intptr_t)src, (intptr_t)w);
    return tex_make_tmp_copy(src, w, h, d, levels);
}

static intptr_t __fastcall stub_create_program(int vprog, int fsh, int vdecl, unsigned* strides, unsigned streams) {
    record_slot_hit(39, (intptr_t)vprog, (intptr_t)fsh);
    return (intptr_t)InterlockedIncrement64(&g_next_handle);
}

static StubBuf* __fastcall stub_create_sbuffer(int struct_size, int elements, unsigned flags, unsigned format, const char* name) {
    record_slot_hit(75, (intptr_t)struct_size, (intptr_t)elements);
    return make_stub_buf((uint32_t)struct_size, (uint32_t)elements, flags, name);
}

static int __fastcall stub_getview(int* x, int* y, int* w, int* h, float* minz, float* maxz) {
    record_slot_hit(112, (intptr_t)x, (intptr_t)y);
    if (x) *x = 0;
    if (y) *y = 0;
    if (w) *w = 1280;
    if (h) *h = 720;
    if (minz) *minz = 0.0f;
    if (maxz) *maxz = 1.0f;
    return 1;
}

// ============================================================================
// Detours
// ============================================================================

static uint32_t __fastcall detour_select_driver(uint32_t* out_code) {
    LONG64 cnt = InterlockedIncrement64(&g_select_driver_calls);
    *(uint32_t*)(g_base + RVA_ACTIVE_DRIVER) = DRV_DX11;
    if (out_code) *out_code = DRV_DX11;
    if (cnt <= 3) {
        log_msg("detour_select_driver (#%lld) -> returning DX11 (stub mode)", (long long)cnt);
    }
    return DRV_DX11;
}

static uint8_t __fastcall detour_d3d_init_driver() {
    InterlockedExchange(&g_init_driver_called, 1);
    *(uint32_t*)(g_base + RVA_ACTIVE_DRIVER) = DRV_DX11;
    void** d3di = (void**)(g_base + RVA_D3DI_TABLE);
    fill_table_impl<D3DI_SLOT_COUNT>(d3di);

    // Override multi-argument resource-creation slots with exact-arity handlers
    d3di[18] = (void*)&stub_create_tex;
    d3di[19] = (void*)&stub_create_cubetex;
    d3di[20] = (void*)&stub_create_voltex;
    d3di[21] = (void*)&stub_create_array_tex;
    d3di[22] = (void*)&stub_create_cube_array_tex;
    d3di[23] = (void*)&stub_create_ddsx_tex;
    d3di[24] = (void*)&stub_alloc_ddsx_tex;
    d3di[32] = (void*)&stub_copy_tex_res_32;
    d3di[33] = (void*)&stub_copy_tex_res_33;
    d3di[39] = (void*)&stub_create_program;
    d3di[75] = (void*)&stub_create_sbuffer;
    d3di[112] = (void*)&stub_getview;
    d3di[249] = (void*)"DirectX 11";

    *(uint8_t*)(g_base + RVA_D3D_INITED_FLAG1) = 1;
    *(uint8_t*)(g_base + RVA_D3D_INITED_FLAG2) = 1;
    *(uint8_t*)(g_base + RVA_D3D_INITED_FLAG3) = 1;
    *(uint32_t*)(g_base + RVA_DX11_INITED_DWORD) = 1;
    *(uint8_t*)(g_base + RVA_DX11_INITED_BYTE) = 1;

    log_msg("detour_d3d_init_driver: populated %u d3di stub slots, set d3d_inited flags",
            (unsigned)D3DI_SLOT_COUNT);
    return 1;
}

static uint8_t __fastcall detour_d3d_init_video(void* hinst, void* main_wnd_proc, const char* wcname,
                                                int ncmdshow, void* main_wnd, void* render_wnd,
                                                void* hicon, const char* title) {
    InterlockedExchange(&g_init_video_called, 1);
    *(uint32_t*)(g_base + RVA_ACTIVE_DRIVER) = DRV_DX11;
    uint8_t* desc = (uint8_t*)(g_base + RVA_DX11_DESC_TEMPLATE);
    *(void**)(g_base + RVA_D3D_DESC_PTR) = (void*)desc;
    desc[0xA4] = 0xA6; // 0xA4 | 0x02 (DX11.0 core caps incl. Sbuf)
    desc[0xA5] = 0xB6; // 0x36 | 0x80 (sets bit 5 0x20 needed by tracer.cpp PS50 path)
    desc[0xA6] = 0x05; // sets bit 2 0x04 read by tracer.cpp
    desc[0xAD] = 0x82; // set at 0x4B8EF92
    *(uint32_t*)(desc + 0xB4) = 0x00000005u; // Dagor ShaderModel 5.0 = (minor<<16)|major
    *(int32_t*)(g_base + RVA_TQL_MEM_QUOTA_KB) = 2097152; // 2 GB KB to avoid strmQuota=-513M+512M log spam
    log_msg("detour_d3d_init_video: pointed Driver3dDesc* -> 0x%llX (caps=[%02X %02X %02X %02X], shaderModel=0x5, mem_quota_kb=2097152)",
            (unsigned long long)RVA_DX11_DESC_TEMPLATE, desc[0xA4], desc[0xA5], desc[0xA6], desc[0xAD]);
    return 1;
}

static uint8_t __fastcall detour_win32_window_init(void* self, void* info) {
    InterlockedIncrement(&g_win_init_blocked);
    if (self) {
        *(void**)((uint8_t*)self + 0x18) = NULL;
    }
    log_msg("detour_win32_window_init: blocked OS window creation, returning true");
    return 1;
}

static void __fastcall detour_win_splash(void* a1, void* a2, void* a3, void* a4) {
    InterlockedIncrement(&g_splash_blocked);
    log_msg("detour_win_splash: blocked splash window");
}

static void* __fastcall detour_wtx_user_dir(void* out_dagor_string) {
    if (!out_dagor_string) return NULL;
    uint8_t* s = (uint8_t*)out_dagor_string;
    *(uint64_t*)(s + 0) = 0;
    *(uint64_t*)(s + 8) = *(uint64_t*)(g_base + RVA_STDMEM_ALLOC_PTR);
    *(uint64_t*)(s + 16) = 0;
    typedef void (__fastcall *SetStrFn)(void*, const char*, int);
    SetStrFn set_str = (SetStrFn)(g_base + RVA_DAGOR_STR_SETSTR);
    set_str(out_dagor_string, g_user_dir, (int)strlen(g_user_dir));
    return out_dagor_string;
}

static void __fastcall detour_session_params_dump(uint8_t* params, const char* tag) {
    if (g_role == ROLE_HOST && params != NULL && (params[0] & 1) != 0 && params[0x30] == 0) {
        memset(params + 0x08, 0, 40);
        strncpy((char*)(params + 0x08), g_bind_ip, 31);
        memcpy(params + 0x28, &g_port, sizeof(g_port));
        params[0x2A] = 0; // IP string mode
        params[0x30] = 1; // hasNetAddr = 1
        memcpy(params + 0x38, &g_session_id, sizeof(g_session_id));
        memcpy(params + 0xE0, g_room_key, sizeof(g_room_key));
        InterlockedIncrement(&g_host_params_patched);
        log_msg("Patched HostParams for UDP listen host: tag='%s' ip=%s port=%u sid=%llu",
                tag ? tag : "(null)", g_bind_ip, (unsigned)g_port, (unsigned long long)g_session_id);
    }
    if (g_orig_session_params_dump) {
        g_orig_session_params_dump(params, tag);
    }
}

static void format_wall_utc(char* buf, size_t cap) {
    SYSTEMTIME st;
    GetSystemTime(&st);
    snprintf(buf, cap, "%04u-%02u-%02uT%02u:%02u:%02u.%03uZ",
             (unsigned)st.wYear, (unsigned)st.wMonth, (unsigned)st.wDay,
             (unsigned)st.wHour, (unsigned)st.wMinute, (unsigned)st.wSecond,
             (unsigned)st.wMilliseconds);
}

static const char* disconnect_reason_name(uint8_t reason) {
    static const char* kNames[9] = {
        "DC_CONNECTION_LOST",
        "DC_CONNECTION_CLOSED",
        "DC_CONNECTION_ATTEMPT_FAILED",
        "DC_CONNECTION_STOPPED",
        "DC_NET_PROTO_MISMATCH",
        "DC_SERVER_FULL",
        "DC_KICK_GENERIC",
        "DC_KICK_INACTIVITY",
        "DC_KICK_ANTICHEAT"
    };
    return (reason < 9) ? kNames[reason] : "DC_UNKNOWN";
}

static bool is_readable_ptr(const void* p, size_t sz);
static void write_report_json();
static void append_metrics_sample(bool force);

static void __fastcall detour_net_observer_on_connect(void* observer, uint8_t* conn) {
    (void)observer;
    uint8_t* mp = *(uint8_t**)(g_base + RVA_MP_PTR);
    if (!mp) return;
    uint32_t conn_id = conn ? *(uint32_t*)(conn + 0x70) : 0xFFFFFFFFu;
    if (conn_id < 64) {
        EnterCriticalSection(&g_host_mp_cs);
        g_conn_active[conn_id] = 1;
        LeaveCriticalSection(&g_host_mp_cs);
    }
    if (mp[0x60] != 0) {
        InterlockedIncrement(&g_host_conn_accepted);
        log_msg("Host observer onConnect: accepted incoming connId=%u", (unsigned)conn_id);
        return;
    }
    PeerOnConnectedFn peer_on_conn = (PeerOnConnectedFn)(g_base + RVA_PEER_ON_CONNECTED);
    peer_on_conn(mp, conn_id);
}

static char* stdmem_strdup(const char* s) {
    if (!s || !s[0]) return NULL;
    void* alloc_obj = *(void**)(g_base + RVA_STDMEM_ALLOC_PTR);
    if (!alloc_obj) return NULL;
    void** vtbl = *(void***)alloc_obj;
    if (!vtbl) return NULL;
    StdMemAllocFn fn = (StdMemAllocFn)vtbl[3]; // +0x18
    size_t len = strlen(s) + 1;
    char* dst = (char*)fn(alloc_obj, len);
    if (!dst) return NULL;
    memcpy(dst, s, len);
    return dst;
}

struct IdBitReader {
    const uint8_t* buf;
    uint32_t len_bytes;
    uint32_t bit_pos;

    uint32_t read_bits_to_u32(uint32_t nbits) {
        if (nbits == 0 || nbits > 32) return 0;
        uint32_t out = 0;
        uint32_t full = nbits >> 3;
        uint32_t rem = nbits & 7;
        for (uint32_t i = 0; i < full; ++i) {
            uint32_t byte_v = 0;
            for (int b = 0; b < 8; ++b) {
                uint32_t idx = bit_pos >> 3;
                uint32_t bit = (idx < len_bytes) ? ((buf[idx] >> (7 - (bit_pos & 7))) & 1u) : 0u;
                byte_v = (byte_v << 1) | bit;
                bit_pos++;
            }
            out |= (byte_v << (i * 8));
        }
        if (rem) {
            uint32_t byte_v = 0;
            for (uint32_t b = 0; b < rem; ++b) {
                uint32_t idx = bit_pos >> 3;
                uint32_t bit = (idx < len_bytes) ? ((buf[idx] >> (7 - (bit_pos & 7))) & 1u) : 0u;
                byte_v = (byte_v << 1) | bit;
                bit_pos++;
            }
            out |= (byte_v << (full * 8));
        }
        return out;
    }

    void read_bytes_field(uint32_t nbits, uint8_t* dst, uint32_t cap, uint32_t* out_bytes) {
        uint32_t full = nbits >> 3;
        uint32_t rem = nbits & 7;
        uint32_t written = 0;
        for (uint32_t i = 0; i < full; ++i) {
            uint8_t byte_v = 0;
            for (int b = 0; b < 8; ++b) {
                uint32_t idx = bit_pos >> 3;
                uint32_t bit = (idx < len_bytes) ? ((buf[idx] >> (7 - (bit_pos & 7))) & 1u) : 0u;
                byte_v = (uint8_t)((byte_v << 1) | bit);
                bit_pos++;
            }
            if (written < cap) dst[written] = byte_v;
            written++;
        }
        if (rem) {
            uint8_t byte_v = 0;
            for (uint32_t b = 0; b < rem; ++b) {
                uint32_t idx = bit_pos >> 3;
                uint32_t bit = (idx < len_bytes) ? ((buf[idx] >> (7 - (bit_pos & 7))) & 1u) : 0u;
                byte_v = (uint8_t)((byte_v << 1) | bit);
                bit_pos++;
            }
            if (written < cap) dst[written] = byte_v;
            written++;
        }
        if (out_bytes) *out_bytes = (written < cap) ? written : cap;
    }

    uint32_t read_compressed_u32() {
        uint32_t v = 0, shift = 0;
        for (int iter = 0; iter < 5; ++iter) {
            uint32_t b = read_bits_to_u32(8);
            v |= (b & 0x7Fu) << shift;
            if (!(b & 0x80u)) break;
            shift += 7;
        }
        return v;
    }

    uint32_t read_size() {
        static const uint32_t kSizeMap[8] = {0, 1, 8, 16, 32, 64, 96, 128};
        uint32_t hdr = read_bits_to_u32(3);
        return (hdr >= 1 && hdr <= 7) ? kSizeMap[hdr] : read_compressed_u32();
    }
};

static void copy_len_prefixed_str(const uint8_t* raw, uint32_t raw_len, char* out, size_t out_cap) {
    if (!out || out_cap == 0) return;
    out[0] = '\0';
    if (!raw || raw_len < 1) return;
    uint32_t slen = raw[0];
    if (1 + slen > raw_len) slen = raw_len - 1;
    if (slen >= out_cap) slen = (uint32_t)(out_cap - 1);
    if (slen > 0) memcpy(out, raw + 1, slen);
    out[slen] = '\0';
}

static bool decode_idfield32_vehicle_req(
    const uint8_t* body, uint32_t body_len,
    char* out_veh, size_t veh_cap,
    char* out_preset, size_t preset_cap,
    char* out_skin, size_t skin_cap,
    uint32_t* out_crew_id,
    int32_t* out_resp_base_id,
    uint8_t* out_bullets_raw, size_t bullets_cap,
    uint32_t* out_bullets_bits
) {
    if (out_veh && veh_cap) out_veh[0] = '\0';
    if (out_preset && preset_cap) out_preset[0] = '\0';
    if (out_skin && skin_cap) out_skin[0] = '\0';
    if (out_crew_id) *out_crew_id = 0;
    if (out_resp_base_id) *out_resp_base_id = -1;
    if (out_bullets_bits) *out_bullets_bits = 0;
    if (!body || body_len < 3) return false;
    uint16_t offset = (uint16_t)(body[0] | (body[1] << 8));
    if (offset >= body_len) return false;

    IdBitReader r = {body, body_len, 16};
    uint32_t mask = r.read_compressed_u32();
    uint32_t body_start_bit = r.bit_pos;

    int fids[32];
    uint32_t sizes[32];
    int nf = 0;
    for (int i = 0; i < 32; ++i) {
        if ((mask >> i) & 1u) fids[nf++] = i;
    }
    r.bit_pos = (uint32_t)offset * 8u;
    for (int i = 0; i < nf; ++i) {
        sizes[i] = r.read_size();
    }
    r.bit_pos = body_start_bit;
    for (int i = 0; i < nf; ++i) {
        uint32_t field_end = r.bit_pos + sizes[i];
        if (fids[i] == 7) {
            uint32_t inner_bits = r.read_compressed_u32();
            r.bit_pos = (r.bit_pos + 7u) & ~7u;
            uint32_t byte_off = r.bit_pos >> 3;
            uint32_t inner_bytes = (inner_bits + 7u) >> 3;
            if (out_bullets_raw && out_bullets_bits &&
                inner_bytes > 0 && inner_bytes <= bullets_cap &&
                byte_off + inner_bytes <= body_len) {
                memcpy(out_bullets_raw, body + byte_off, inner_bytes);
                *out_bullets_bits = inner_bits;
            }
            r.bit_pos = field_end;
            continue;
        }
        uint8_t tmp[1024];
        uint32_t got = 0;
        if (sizes[i] > (uint32_t)sizeof(tmp) * 8u) {
            r.bit_pos = field_end;
            continue;
        }
        r.read_bytes_field(sizes[i], tmp, (uint32_t)sizeof(tmp), &got);
        if (fids[i] == 1) {
            copy_len_prefixed_str(tmp, got, out_veh, veh_cap);
        } else if (fids[i] == 2) {
            copy_len_prefixed_str(tmp, got, out_preset, preset_cap);
        } else if (fids[i] == 4) {
            copy_len_prefixed_str(tmp, got, out_skin, skin_cap);
        } else if (fids[i] == 8 && out_crew_id) {
            uint32_t cid = 0;
            for (uint32_t k = 0; k < got && k < 4; ++k) {
                cid |= ((uint32_t)tmp[k]) << (k * 8);
            }
            *out_crew_id = cid;
        } else if (fids[i] == 9 && out_resp_base_id) {
            uint32_t rbid = 0;
            for (uint32_t k = 0; k < got && k < 4; ++k) {
                rbid |= ((uint32_t)tmp[k]) << (k * 8);
            }
            *out_resp_base_id = (int32_t)rbid;
        }
        r.bit_pos = field_end;
    }
    return (out_veh && out_veh[0] != '\0');
}

struct IdBitWriter {
    uint8_t* buf;
    uint32_t cap_bytes;
    uint32_t bits_used;

    void write_bit(uint32_t b) {
        uint32_t idx = bits_used >> 3;
        if (idx < cap_bytes) {
            if (b & 1u) buf[idx] |= (uint8_t)(1u << (7 - (bits_used & 7)));
        }
        bits_used++;
    }
    void write_bits(const uint8_t* raw, uint32_t nbits) {
        uint32_t full = nbits >> 3;
        uint32_t rem = nbits & 7;
        for (uint32_t i = 0; i < full; ++i) {
            uint8_t v = raw[i];
            for (int b = 7; b >= 0; --b) write_bit((v >> b) & 1u);
        }
        if (rem) {
            uint8_t v = raw[full];
            for (int b = (int)rem - 1; b >= 0; --b) write_bit((v >> b) & 1u);
        }
    }
    void write_u8(uint8_t v) { write_bits(&v, 8); }
    void write_compressed_u32(uint32_t v) {
        while (true) {
            uint8_t b = (uint8_t)(v & 0x7Fu);
            v >>= 7;
            if (v) {
                write_u8((uint8_t)(b | 0x80u));
            } else {
                write_u8(b);
                break;
            }
        }
    }
    void write_size(uint32_t nbits) {
        uint8_t hdr = 0;
        switch (nbits) {
            case 1: hdr = 1; break;
            case 8: hdr = 2; break;
            case 16: hdr = 3; break;
            case 32: hdr = 4; break;
            case 64: hdr = 5; break;
            case 96: hdr = 6; break;
            case 128: hdr = 7; break;
            default: hdr = 0; break;
        }
        for (int b = 2; b >= 0; --b) write_bit((hdr >> b) & 1u);
        if (hdr == 0) write_compressed_u32(nbits);
    }
    void align_byte() {
        uint32_t r = bits_used & 7u;
        if (r) bits_used += (8u - r);
    }
    uint32_t byte_len() const { return (bits_used + 7u) >> 3; }
};

static size_t build_vehicle_select_ack(
    uint8_t* out, size_t cap,
    const char* veh, const char* preset,
    uint32_t crew_id, uint8_t err
) {
    if (!out || cap < 64) return 0;
    memset(out, 0, cap);
    out[0] = WT_PKT_MPI;
    out[1] = 0x07; out[2] = 0x58; // OID 0x5807
    out[3] = 0x1E; out[4] = 0xB0; // MID 0xB01E

    size_t vlen = veh ? strlen(veh) : 0;
    size_t plen = preset ? strlen(preset) : 0;
    if (vlen > 90) vlen = 90;
    if (plen > 90) plen = 90;
    uint8_t vf[96]; vf[0] = (uint8_t)vlen; if (vlen) memcpy(vf + 1, veh, vlen);
    uint8_t pf[96]; pf[0] = (uint8_t)plen; if (plen) memcpy(pf + 1, preset, plen);
    uint8_t cf[4];
    cf[0] = (uint8_t)(crew_id & 0xFFu);
    cf[1] = (uint8_t)((crew_id >> 8) & 0xFFu);
    cf[2] = (uint8_t)((crew_id >> 16) & 0xFFu);
    cf[3] = (uint8_t)((crew_id >> 24) & 0xFFu);

    IdBitWriter bw = {out + 5, (uint32_t)(cap - 5), 16}; // reserve u16 offset at bytes 0..1
    bw.write_compressed_u32(0x1Eu); // fields 1,2,3,4
    uint32_t sz[4];
    uint32_t b0 = bw.bits_used; bw.write_bits(&err, 8); sz[0] = bw.bits_used - b0;
    uint32_t b1 = bw.bits_used; bw.write_bits(vf, (uint32_t)(1 + vlen) * 8u); sz[1] = bw.bits_used - b1;
    uint32_t b2 = bw.bits_used; bw.write_bits(pf, (uint32_t)(1 + plen) * 8u); sz[2] = bw.bits_used - b2;
    uint32_t b3 = bw.bits_used; bw.write_bits(cf, 32); sz[3] = bw.bits_used - b3;
    bw.align_byte();
    uint16_t off = (uint16_t)bw.byte_len();
    out[5] = (uint8_t)(off & 0xFFu);
    out[6] = (uint8_t)((off >> 8) & 0xFFu);
    for (int i = 0; i < 4; ++i) bw.write_size(sz[i]);
    bw.align_byte();
    return 5u + (size_t)bw.byte_len();
}

static bool http_get_local_path(const char* base_url, const char* path_and_query, uint8_t* out_buf, size_t out_cap, size_t* out_len, bool allow_empty = false) {
    *out_len = 0;
    if (!base_url || !base_url[0] || !path_and_query || !path_and_query[0] || !out_buf || out_cap < 16) return false;
    const char* p = base_url;
    if (_strnicmp(p, "http://", 7) == 0) p += 7;
    char host[64] = {0};
    int port = 80;
    const char* slash = strchr(p, '/');
    const char* host_end = slash ? slash : (p + strlen(p));
    const char* colon = (const char*)memchr(p, ':', (size_t)(host_end - p));
    if (colon) {
        size_t hlen = (size_t)(colon - p);
        if (hlen == 0 || hlen >= sizeof(host)) return false;
        memcpy(host, p, hlen);
        host[hlen] = '\0';
        port = atoi(colon + 1);
    } else {
        size_t hlen = (size_t)(host_end - p);
        if (hlen == 0 || hlen >= sizeof(host)) return false;
        memcpy(host, p, hlen);
        host[hlen] = '\0';
    }
    if (port <= 0 || port > 65535) return false;

    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) return false;
    DWORD timeout_ms = 1500;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char*)&timeout_ms, sizeof(timeout_ms));
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, (const char*)&timeout_ms, sizeof(timeout_ms));

    struct sockaddr_in addr;
    ZeroMemory(&addr, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons((u_short)port);
    addr.sin_addr.s_addr = inet_addr(host);
    if (addr.sin_addr.s_addr == INADDR_NONE) {
        closesocket(s);
        return false;
    }
    if (connect(s, (struct sockaddr*)&addr, sizeof(addr)) != 0) {
        closesocket(s);
        return false;
    }

    char req[1024];
    int rlen = snprintf(req, sizeof(req),
                        "GET %s HTTP/1.0\r\nHost: %s:%d\r\nConnection: close\r\n\r\n",
                        path_and_query, host, port);
    if (rlen <= 0 || rlen >= (int)sizeof(req)) {
        closesocket(s);
        return false;
    }
    int sent = send(s, req, rlen, 0);
    if (sent != rlen) {
        closesocket(s);
        return false;
    }

    uint8_t raw_buf[65536];
    size_t total = 0;
    while (total < sizeof(raw_buf)) {
        int n = recv(s, (char*)raw_buf + total, (int)(sizeof(raw_buf) - total), 0);
        if (n <= 0) break;
        total += (size_t)n;
    }
    closesocket(s);
    if (total < 12) return false;
    if (memcmp(raw_buf, "HTTP/1.", 7) != 0) return false;
    const char* sp = (const char*)memchr(raw_buf, ' ', total < 16 ? total : 16);
    if (!sp || atoi(sp + 1) != 200) return false;

    const uint8_t* body = NULL;
    for (size_t i = 0; i + 3 < total; ++i) {
        if (raw_buf[i] == '\r' && raw_buf[i + 1] == '\n' &&
            raw_buf[i + 2] == '\r' && raw_buf[i + 3] == '\n') {
            body = raw_buf + i + 4;
            break;
        }
    }
    if (!body) return false;
    size_t blen = total - (size_t)(body - raw_buf);
    if ((!allow_empty && blen == 0) || blen > out_cap) return false;
    if (blen > 0) memcpy(out_buf, body, blen);
    *out_len = blen;
    return true;
}

static bool http_get_local_bytes(const char* base_url, uint64_t uid, uint8_t* out_buf, size_t out_cap, size_t* out_len) {
    *out_len = 0;
    if (!base_url || !base_url[0]) return false;
    const char* p = base_url;
    if (_strnicmp(p, "http://", 7) == 0) p += 7;
    const char* slash = strchr(p, '/');
    const char* path = slash ? slash : "/";
    char pq[768];
    int n = snprintf(pq, sizeof(pq), "%s?uid=%llu", path, (unsigned long long)uid);
    if (n <= 0 || n >= (int)sizeof(pq)) return false;
    return http_get_local_path(base_url, pq, out_buf, out_cap, out_len, false);
}

struct SetPlayerConnIdCtx {
    int32_t target_pid;
    int32_t new_conn_id;
    int32_t prev_conn_id;
    bool updated;
};

struct EcsQueryFunctor {
    EcsQueryCbFn fn;
    void* ctx;
};

static uint8_t __fastcall ecs_set_player_conn_id_cb(void* raw_ctx, void* qv) {
    SetPlayerConnIdCtx* ctx = (SetPlayerConnIdCtx*)raw_ctx;
    if (!ctx || !is_readable_ptr(qv, 0x10)) return 1;
    uint16_t begin = *(uint16_t*)((uint8_t*)qv + 0x02);
    uint32_t end   = *(uint32_t*)((uint8_t*)qv + 0x04);
    void** comps   = *(void***)((uint8_t*)qv + 0x08);
    if (!is_readable_ptr(comps, 5 * sizeof(void*))) return 1;
    int32_t* conn_ids   = (int32_t*)comps[0];
    const int32_t* pids = (const int32_t*)comps[4];
    if (!conn_ids || !pids) return 1;
    for (uint32_t i = begin; i < end; ++i) {
        if (pids[i] == ctx->target_pid) {
            ctx->prev_conn_id = conn_ids[i];
            conn_ids[i] = ctx->new_conn_id;
            ctx->updated = true;
            return 0; // Stop
        }
    }
    return 1; // Continue
}

static bool host_ecs_set_player_conn_id(int32_t target_pid, int32_t new_conn_id, int32_t* out_prev) {
    uint32_t qid = *(uint32_t*)(g_base + RVA_QUERY_GET_ALL_PLAYERS);
    if (qid == 0 || qid == 0xFFFFFFFFu) return false;
    SetPlayerConnIdCtx ctx = {target_pid, new_conn_id, -999, false};
    EcsQueryFunctor f = {&ecs_set_player_conn_id_cb, &ctx};
    EcsPerformQueryFn pq = (EcsPerformQueryFn)(g_base + RVA_ECS_PERFORM_QUERY);
    pq((void*)(g_base + RVA_G_ENTITY_MGR), qid, &f, NULL);
    if (out_prev) *out_prev = ctx.prev_conn_id;
    return ctx.updated;
}

static void __fastcall detour_net_observer_on_disconnect(void* observer, uint8_t* conn, uint8_t reason) {
    (void)observer;
    uint8_t* mp = *(uint8_t**)(g_base + RVA_MP_PTR);
    uint32_t conn_id = conn ? *(uint32_t*)(conn + 0x70) : 0u;
    int32_t pid = -1;

    EnterCriticalSection(&g_host_mp_cs);
    if (conn_id < 64) {
        pid = (int32_t)g_conn_to_pid[conn_id];
        g_conn_active[conn_id] = 0;
        g_conn_to_pid[conn_id] = -1;
    }
    if (pid > 0 && pid < 64 && g_pid_conn_id[pid] == (int32_t)conn_id) {
        g_pid_active[pid] = 0;
        g_pid_conn_id[pid] = -1;
        g_pid_cleaned[pid] = 0;
        g_pid_econ_sent[pid] = 0;
        g_pid_leave_req[pid] = 0;
        ZeroMemory(&g_pid_veh_req[pid], sizeof(g_pid_veh_req[pid]));
        g_pid_disconnect_tick[pid] = GetTickCount();
    }
    LONG idx = InterlockedIncrement(&g_disconnect_event_count) - 1;
    if (idx >= 0 && idx < MAX_DISCONNECT_EVENTS) {
        DisconnectEvent* ev = &g_disconnect_events[idx];
        format_wall_utc(ev->wall_utc, sizeof(ev->wall_utc));
        ev->uptime_ms = GetTickCount();
        ev->mission_time = g_mission_time_last;
        ev->conn_id = conn_id;
        ev->pid = pid;
        ev->reason_code = reason;
        strncpy(ev->reason_name, disconnect_reason_name(reason), sizeof(ev->reason_name) - 1);
        ev->reason_name[sizeof(ev->reason_name) - 1] = '\0';
    }
    LeaveCriticalSection(&g_host_mp_cs);

    log_msg("NET_ON_DISCONNECT #%ld mt=%.3f connId=%u pid=%d reason=%u(%s) conn=%s",
            (long)(idx + 1), (double)g_mission_time_last, (unsigned)conn_id, (int)pid,
            (unsigned)reason, disconnect_reason_name(reason), conn ? "nonnull" : "null");

    if (g_respawn_mode && mp && mp[0x60] == 1 && pid > 0) {
        int32_t prev_ecs_cid = -999;
        bool ecs_ok = host_ecs_set_player_conn_id((int32_t)pid, -1, &prev_ecs_cid);
        log_msg("HOST_ECS_CLEAR_CONNID pid=%d updated=%d prev=%d", pid, ecs_ok ? 1 : 0, (int)prev_ecs_cid);
    }

    if (g_role == ROLE_PEER && !g_windowed_mode) {
        log_msg("PEER_HOST_DISCONNECTED reason=%u(%s) -> scheduling clean quit_game(0, NULL)",
                (unsigned)reason, disconnect_reason_name(reason));
        InterlockedExchange(&g_peer_host_lost_stop, 1);
        return;
    }

    if (!mp) return;
    MpOnDisconnectedFn mp_on_disc = (MpOnDisconnectedFn)(g_base + RVA_MP_ON_DISCONNECTED);
    if (conn) {
        mp_on_disc(mp, conn_id, reason);
    } else if (mp[0x60] == 0) {
        mp_on_disc(mp, 0, reason);
    }
}

static uint8_t __fastcall detour_net_observer_on_packet(void* observer, uint8_t* pkt) {
    uint8_t* mp = *(uint8_t**)(g_base + RVA_MP_PTR);
    if (mp && mp[0x60] == 1 && pkt != NULL) {
        uint16_t conn_id = *(uint16_t*)(pkt + 0x00);
        const uint8_t* sys_addr = pkt + 0x04;
        uint32_t pkt_len = *(uint32_t*)(pkt + 0x0C);
        const uint8_t* pkt_data = *(const uint8_t**)(pkt + 0x18);
        if (pkt_data && pkt_len >= 91 && pkt_data[0] == WT_PKT_JOIN_REQUEST) {
            uint64_t peer_uid = 0;
            memcpy(&peer_uid, pkt_data + 1, sizeof(peer_uid));
            char peer_nick[65];
            memcpy(peer_nick, pkt_data + 9, 64);
            peer_nick[64] = '\0';

            uint32_t pcount = *(uint32_t*)(g_base + RVA_PLAYERS_COUNT);
            void** players = *(void***)(g_base + RVA_PLAYERS_ARRAY_PTR);
            if (pcount < 2 || !players) {
                log_msg("Host 0x60 ERROR: invalid players table (count=%u ptr=0x%llX)",
                        (unsigned)pcount, (unsigned long long)(uintptr_t)players);
                return g_orig_net_observer_on_packet ? g_orig_net_observer_on_packet(observer, pkt) : 0;
            }

            uint32_t assigned_pid = 0;
            bool reused_slot = false;
            uint32_t max_pid = (pcount > 64) ? 63u : (pcount - 1u);
            EnterCriticalSection(&g_host_mp_cs);
            if (conn_id < 64 && g_conn_to_pid[conn_id] > 0 && (uint32_t)g_conn_to_pid[conn_id] <= max_pid) {
                assigned_pid = (uint32_t)g_conn_to_pid[conn_id];
            } else {
                // Priority 1: reconnect same uid to its existing pid slot
                if (peer_uid != 0) {
                    for (uint32_t cand = 1; cand <= max_pid; ++cand) {
                        if (g_pid_uid[cand] == (int64_t)peer_uid) {
                            assigned_pid = cand;
                            reused_slot = true;
                            if (g_pid_active[cand]) {
                                int32_t old_cid = g_pid_conn_id[cand];
                                if (old_cid >= 0 && old_cid < 64 && old_cid != (int32_t)conn_id) {
                                    g_conn_to_pid[old_cid] = -1;
                                    g_conn_active[old_cid] = 0;
                                }
                            }
                            break;
                        }
                    }
                }
                // Count active players per army for balanced team assignment
                uint32_t cnt_t1 = 0, cnt_t2 = 0;
                for (uint32_t cand = 1; cand <= max_pid; ++cand) {
                    if (!g_pid_active[cand]) continue;
                    uint8_t a = g_pid_army[cand];
                    if (a == 0) {
                        uint8_t* pl = (uint8_t*)players[cand];
                        uint8_t* u = is_readable_ptr(pl, 0x860) ? (uint8_t*)(*(uint64_t*)(pl + 0x848) & ~1ULL) : NULL;
                        if (is_readable_ptr(u, OFF_UNIT_ARMY + 4)) a = u[OFF_UNIT_ARMY];
                    }
                    if (a == 1) cnt_t1++;
                    else if (a == 2) cnt_t2++;
                }
                uint8_t desired_army = (cnt_t1 <= cnt_t2) ? 1u : 2u;

                // Priority 2: unused slot with preset unit (prefer desired_army first)
                if (assigned_pid == 0) {
                    for (uint32_t cand = 1; cand <= max_pid; ++cand) {
                        if (g_pid_uid[cand] == 0 && !g_pid_active[cand]) {
                            uint8_t* pl = (uint8_t*)players[cand];
                            uint8_t* u = is_readable_ptr(pl, 0x860) ? (uint8_t*)(*(uint64_t*)(pl + 0x848) & ~1ULL) : NULL;
                            if (is_readable_ptr(u, OFF_UNIT_INFO + 0x10) && u[OFF_UNIT_ARMY] == desired_army) {
                                assigned_pid = cand;
                                break;
                            }
                        }
                    }
                }
                if (assigned_pid == 0) {
                    for (uint32_t cand = 1; cand <= max_pid; ++cand) {
                        if (g_pid_uid[cand] == 0 && !g_pid_active[cand]) {
                            uint8_t* pl = (uint8_t*)players[cand];
                            uint8_t* u = is_readable_ptr(pl, 0x860) ? (uint8_t*)(*(uint64_t*)(pl + 0x848) & ~1ULL) : NULL;
                            if (is_readable_ptr(u, OFF_UNIT_INFO + 0x10)) {
                                assigned_pid = cand;
                                break;
                            }
                        }
                    }
                }
                // Priority 3: offline slot with preset unit (prefer desired_army first)
                if (assigned_pid == 0) {
                    for (uint32_t cand = 1; cand <= max_pid; ++cand) {
                        if (!g_pid_active[cand]) {
                            uint8_t* pl = (uint8_t*)players[cand];
                            uint8_t* u = is_readable_ptr(pl, 0x860) ? (uint8_t*)(*(uint64_t*)(pl + 0x848) & ~1ULL) : NULL;
                            if (is_readable_ptr(u, OFF_UNIT_INFO + 0x10) && u[OFF_UNIT_ARMY] == desired_army) {
                                assigned_pid = cand;
                                break;
                            }
                        }
                    }
                }
                if (assigned_pid == 0) {
                    for (uint32_t cand = 1; cand <= max_pid; ++cand) {
                        if (!g_pid_active[cand]) {
                            uint8_t* pl = (uint8_t*)players[cand];
                            uint8_t* u = is_readable_ptr(pl, 0x860) ? (uint8_t*)(*(uint64_t*)(pl + 0x848) & ~1ULL) : NULL;
                            if (is_readable_ptr(u, OFF_UNIT_INFO + 0x10)) {
                                assigned_pid = cand;
                                break;
                            }
                        }
                    }
                }
                // Priority 4: any offline slot
                if (assigned_pid == 0) {
                    for (uint32_t cand = 1; cand <= max_pid; ++cand) {
                        if (!g_pid_active[cand]) {
                            assigned_pid = cand;
                            break;
                        }
                    }
                }
            }

            if (assigned_pid == 0) {
                LeaveCriticalSection(&g_host_mp_cs);
                log_msg("Host 0x60 SERVER_FULL: no free pid slot for connId=%u uid=%llu (max_pid=%u)",
                        (unsigned)conn_id, (unsigned long long)peer_uid, (unsigned)max_pid);
                return 0;
            }

            if (conn_id < 64) {
                g_conn_to_pid[conn_id] = (int16_t)assigned_pid;
                g_conn_active[conn_id] = 1;
            }
            g_pid_uid[assigned_pid] = (int64_t)peer_uid;
            g_pid_conn_id[assigned_pid] = (int32_t)conn_id;
            g_pid_active[assigned_pid] = 1;
            g_pid_cleaned[assigned_pid] = 0;
            g_pid_disconnect_tick[assigned_pid] = 0;
            if (reused_slot) {
                g_host_unit_role_inited_ptr[assigned_pid] = NULL;
                g_host_unit_dmode_inited_ptr[assigned_pid] = NULL;
                InterlockedIncrement(&g_reconnect_reuses);
                log_msg("Host 0x60 RECONNECT uid=%llu -> reusing pid=%u (connId=%u)",
                        (unsigned long long)peer_uid, (unsigned)assigned_pid, (unsigned)conn_id);
            }

            if (players[assigned_pid]) {
                MPlayerSetConnIdFn set_cid = (MPlayerSetConnIdFn)(g_base + RVA_MPLAYER_SET_CONN_ID);
                set_cid(players[assigned_pid], sys_addr, conn_id);

                MpVarOnChangeFn on_chg = (MpVarOnChangeFn)(g_base + RVA_MPVAR_ON_CHANGE);
                uint8_t* pl = (uint8_t*)players[assigned_pid];
                uint8_t info[0x5A];
                memcpy(info, pl + 0xB8, 0x5A);
                int64_t puid = (int64_t)peer_uid;
                memcpy(info, &puid, sizeof(puid));
                memset(info + 8, 0, 65);
                strncpy((char*)(info + 8), peer_nick, 64);
                if (memcmp(pl + 0xB8, info, 0x5A) != 0) {
                    on_chg(pl + 0x98, pl, info);
                    memcpy(pl + 0xB8, info, 0x5A);
                }

                uint32_t old_f = *(uint32_t*)(pl + 0x1D8);
                uint32_t new_f = (old_f | 0x40u) & ~0x80u;
                if (new_f != old_f) {
                    on_chg(pl + 0x1B8, pl, &new_f);
                    *(uint32_t*)(pl + 0x1D8) = new_f;
                }
                if (reused_slot) {
                    *(uint32_t*)(pl + 0x90) &= ~0x100u;
                }
                if (g_respawn_mode) {
                    *(uint32_t*)(pl + 0x90) &= ~0x40000u;
                } else {
                    *(uint32_t*)(pl + 0x90) |= 0x40000u;
                }
                uint8_t* au = (uint8_t*)(*(uint64_t*)(pl + 0x848) & ~1ULL);
                uint8_t assigned_army = is_readable_ptr(au, OFF_UNIT_ARMY + 4) ? au[OFF_UNIT_ARMY] : 0;
                if (g_respawn_mode) {
                    if (assigned_army != 1 && assigned_army != 2) {
                        uint32_t rt1 = 0, rt2 = 0;
                        for (uint32_t cand = 1; cand <= max_pid; ++cand) {
                            if (cand == assigned_pid || !g_pid_active[cand]) continue;
                            if (g_pid_army[cand] == 1) rt1++;
                            else if (g_pid_army[cand] == 2) rt2++;
                        }
                        assigned_army = (rt1 <= rt2) ? 1u : 2u;
                    }
                    MPlayerSetTeamFn set_player_team = (MPlayerSetTeamFn)(g_base + RVA_MPLAYER_SET_TEAM);
                    set_player_team(pl, assigned_army, "wt_aces_respawn_join");
                    g_pid_army[assigned_pid] = assigned_army;
                    g_pid_last_pstate[assigned_pid] = 0;
                    g_pid_econ_sent[assigned_pid] = 0;
                    g_pid_leave_req[assigned_pid] = 0;
                    ZeroMemory(&g_pid_veh_req[assigned_pid], sizeof(g_pid_veh_req[assigned_pid]));
                } else {
                    g_pid_army[assigned_pid] = assigned_army;
                }
                log_msg("Host 0x60 assigned pid=%u uid=%llu army=%u respawn_mode=%d pl_flags=0x%X pl_flags2=0x%X (old=0x%X)",
                        (unsigned)assigned_pid, (unsigned long long)peer_uid, (unsigned)assigned_army,
                        g_respawn_mode ? 1 : 0,
                        *(uint32_t*)(pl + 0x90), *(uint32_t*)(pl + 0x1D8), old_f);
            }
            LeaveCriticalSection(&g_host_mp_cs);

            if (g_respawn_mode) {
                int32_t prev_ecs_cid = -999;
                bool ecs_ok = host_ecs_set_player_conn_id((int32_t)assigned_pid, (int32_t)conn_id, &prev_ecs_cid);
                log_msg("HOST_ECS_SET_CONNID pid=%u connId=%u updated=%d prev=%d",
                        (unsigned)assigned_pid, (unsigned)conn_id, ecs_ok ? 1 : 0, (int)prev_ecs_cid);
                PropsFlushFullFn flush_props = (PropsFlushFullFn)(g_base + RVA_PROPS_FLUSH_FULL);
                flush_props((int32_t)conn_id, 0);
                log_msg("HOST_PROPS_FLUSH_FULL pid=%u connId=%u", (unsigned)assigned_pid, (unsigned)conn_id);
            }

            if (g_mis_binblk_len == 0 || g_empty_binblk_len == 0) {
                log_msg("Host 0x60 ERROR: binary blk not ready (mis=%zu empty=%zu)",
                        g_mis_binblk_len, g_empty_binblk_len);
                return g_orig_net_observer_on_packet ? g_orig_net_observer_on_packet(observer, pkt) : 0;
            }

            uint8_t* bs_buf = (uint8_t*)VirtualAlloc(NULL, 65536, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
            if (!bs_buf) {
                log_msg("Host 0x60 ERROR: VirtualAlloc failed");
                return 0;
            }

            DagorBitStream bs;
            bs.bits_used = 0;
            bs.alloc_bits = 65536u * 8u;
            bs.read_offset = 0;
            bs.pad0 = 0;
            bs.data = bs_buf;
            bs.alloc = *(void**)(g_base + RVA_STDMEM_PTR);

            BitStreamWriteBitsFn write_bits = (BitStreamWriteBitsFn)(g_base + RVA_BITSTREAM_WRITE_BITS);
            WriteCompressedBlobFn write_blob = (WriteCompressedBlobFn)(g_base + RVA_WRITE_COMPRESSED_BLOB);
            EnetDriverSendFn drv_send = (EnetDriverSendFn)(g_base + RVA_ENET_DRIVER_SEND);

            uint8_t host_mp_state = mp[0x308];
            uint8_t pkt_id = WT_PKT_JOIN_REPLY;
            uint16_t proto_ver = WT_PROTO_VER_0X57;
            uint8_t host_pid = 0xFA; // Host is dedicated-style slot 250
            uint8_t my_pid = (uint8_t)assigned_pid;
            uint8_t mp_state = (host_mp_state >= 4) ? host_mp_state : 7; // IN_FLIGHT
            uint16_t f26a = 0;
            uint8_t max_p = (uint8_t)(pcount > 250 ? 250 : pcount);
            uint16_t flags = 0;
            uint16_t msg_id_cnt = 0xFFFF;
            uint8_t ugc_url[40];
            memset(ugc_url, 0, sizeof(ugc_url));
            uint8_t vec_cnt = 0;
            uint8_t has_third_padded = 0;

            write_bits(&bs, &pkt_id, 8);
            write_bits(&bs, &proto_ver, 16);
            write_bits(&bs, &host_pid, 8);
            write_bits(&bs, &my_pid, 8);
            write_bits(&bs, &mp_state, 8);
            write_bits(&bs, &f26a, 16);
            write_bits(&bs, &max_p, 8);
            write_bits(&bs, &flags, 16);
            write_bits(&bs, &msg_id_cnt, 16);
            write_bits(&bs, ugc_url, 320);
            write_bits(&bs, &vec_cnt, 8);
            write_bits(&bs, &has_third_padded, 8);

            ByteSlice blk1 = {g_mis_binblk, (uint64_t)g_mis_binblk_len};
            write_blob(&bs, &blk1);
            bs.bits_used = (bs.bits_used & 0x80000000u) | (((bs.bits_used & 0x7FFFFFFFu) + 7u) & ~7u);

            ByteSlice blk2 = {g_empty_binblk, (uint64_t)g_empty_binblk_len};
            write_blob(&bs, &blk2);

            uint32_t out_bytes = ((bs.bits_used & 0x7FFFFFFFu) + 7u) >> 3;
            ByteSlice out_slice = {bs.data, (uint64_t)out_bytes};
            void* drv = *(void**)(mp + 0x248);
            uint8_t send_ok = drv ? drv_send(drv, &out_slice, 2, 2, 0, conn_id, 0, 0) : 0;
            if (send_ok) {
                InterlockedIncrement(&g_host_join_replies_sent);
            }
            log_msg("Host 0x60->0x57 reply: connId=%u uid=%llu nick='%s' host_pid=%u my_pid=%u host_state=%u reply_state=%u blk1=%zu blk2=%zu out_bytes=%u send_ok=%u",
                    (unsigned)conn_id, (unsigned long long)peer_uid, peer_nick,
                    (unsigned)host_pid, (unsigned)my_pid, (unsigned)host_mp_state, (unsigned)mp_state,
                    g_mis_binblk_len, g_empty_binblk_len, (unsigned)out_bytes, (unsigned)send_ok);

            if (bs.data == bs_buf) {
                VirtualFree(bs_buf, 0, MEM_RELEASE);
            }
            return 1;
        } else if (g_respawn_mode && pkt_data && pkt_len >= 1) {
            uint8_t pid_byte = pkt_data[0];
            if (pid_byte == WT_PKT_MPI && pkt_len >= 5) {
                uint16_t oid = (uint16_t)(pkt_data[1] | (pkt_data[2] << 8));
                uint16_t mid = (uint16_t)(pkt_data[3] | (pkt_data[4] << 8));
                if (oid == 0x5808 && mid == 0xB01D) {
                    char veh[96] = {0}, preset[96] = {0}, skin[96] = {0};
                    uint32_t crew_id = 0;
                    int32_t resp_base_id = -1;
                    uint8_t bullets_raw[512] = {0};
                    uint32_t bullets_bits = 0;
                    bool ok = decode_idfield32_vehicle_req(
                        pkt_data + 5, pkt_len - 5,
                        veh, sizeof(veh), preset, sizeof(preset), skin, sizeof(skin),
                        &crew_id, &resp_base_id,
                        bullets_raw, sizeof(bullets_raw), &bullets_bits
                    );
                    if (!preset[0]) strncpy(preset, "tank_weapon_preset_default", sizeof(preset) - 1);
                    int32_t rpid = -1;
                    EnterCriticalSection(&g_host_mp_cs);
                    if (conn_id < 64) rpid = g_conn_to_pid[conn_id];
                    if (ok && rpid > 0 && rpid < 64) {
                        PendingVehicleChange* req = &g_pid_veh_req[rpid];
                        req->pending = true;
                        req->conn_id = conn_id;
                        req->crew_id = crew_id;
                        req->resp_base_id = resp_base_id;
                        strncpy(req->vehicle, veh, sizeof(req->vehicle) - 1);
                        req->vehicle[sizeof(req->vehicle) - 1] = '\0';
                        strncpy(req->preset, preset, sizeof(req->preset) - 1);
                        req->preset[sizeof(req->preset) - 1] = '\0';
                        strncpy(req->skin, skin, sizeof(req->skin) - 1);
                        req->skin[sizeof(req->skin) - 1] = '\0';
                        req->bullets_bits = bullets_bits;
                        if (bullets_bits > 0) {
                            uint32_t bbytes = (bullets_bits + 7u) >> 3;
                            if (bbytes > sizeof(req->bullets_raw)) bbytes = (uint32_t)sizeof(req->bullets_raw);
                            memcpy(req->bullets_raw, bullets_raw, bbytes);
                        } else {
                            ZeroMemory(req->bullets_raw, sizeof(req->bullets_raw));
                        }
                    }
                    LeaveCriticalSection(&g_host_mp_cs);
                    log_msg("HOST_VEH_REQ_RX pid=%d connId=%u ok=%d veh='%s' preset='%s' skin='%s' crew=%u resp_base=%d bul_bits=%u len=%u",
                            (int)rpid, (unsigned)conn_id, ok ? 1 : 0, veh, preset, skin, (unsigned)crew_id, (int)resp_base_id, (unsigned)bullets_bits, (unsigned)pkt_len);
                    return 1;
                }
                if (mid == 0xF010) {
                    int32_t lpid = -1;
                    EnterCriticalSection(&g_host_mp_cs);
                    if (conn_id < 64) lpid = g_conn_to_pid[conn_id];
                    if (lpid > 0 && lpid < 64) {
                        g_pid_leave_req[lpid] = 1;
                    }
                    LeaveCriticalSection(&g_host_mp_cs);
                    log_msg("HOST_RX_LEAVE_MP_0xF010 connId=%u pid=%d oid=0x%04X len=%u",
                            (unsigned)conn_id, (int)lpid, (unsigned)oid, (unsigned)pkt_len);
                }
            }
            // Skip high-freq time sync, set_id echo, 0xB067 bulk queries, and 0xB11D look updates.
            bool is_b067 = (pid_byte == WT_PKT_MPI && pkt_len >= 5 && pkt_data[3] == 0x67 && pkt_data[4] == 0xB0);
            bool is_b11d = (pid_byte == WT_PKT_MPI && pkt_len >= 5 && pkt_data[1] == 0x02 && pkt_data[2] == 0x58 && pkt_data[3] == 0x1D && pkt_data[4] == 0xB1);
            if (pid_byte != WT_PKT_TIME_SYNC && pid_byte != WT_PKT_JOIN_REPLY && !is_b067 && !is_b11d) {
                LONG lc = InterlockedIncrement(&g_respawn_rx_logged);
                if (lc <= 160) {
                    char hexbuf[64] = {0};
                    uint32_t dump_n = pkt_len < 20 ? pkt_len : 20;
                    for (uint32_t hi = 0; hi < dump_n; ++hi) {
                        snprintf(hexbuf + hi * 2, sizeof(hexbuf) - hi * 2, "%02X", pkt_data[hi]);
                    }
                    log_msg("HOST_RESPAWN_RX #%ld connId=%u pkt=0x%02X len=%u hex=%s",
                            (long)lc, (unsigned)conn_id, (unsigned)pid_byte, (unsigned)pkt_len, hexbuf);
                }
            }
        }
    }
    return g_orig_net_observer_on_packet ? g_orig_net_observer_on_packet(observer, pkt) : 0;
}

static void __fastcall detour_on_host_conn_ok(void* self) {
    if (g_orig_on_host_conn_ok) {
        g_orig_on_host_conn_ok(self);
    }
    if (g_role == ROLE_PEER && InterlockedCompareExchange(&g_peer_host_conn_ok, 1, 0) == 0) {
        log_msg("Peer onHostConnectionOk fired -> calling native do_start_flight()");
        DoStartFlightFn do_start = (DoStartFlightFn)(g_base + RVA_DO_START_FLIGHT);
        do_start();
    }
}

static void __fastcall detour_gui_load_scene(void* gui_scene, const char* scene_name) {
    if (is_headless_mission_or_mp() && scene_name && strcmp(scene_name, "startscreen") == 0) {
        InterlockedIncrement(&g_startscreen_suppressed);
        log_msg("Suppressed gui_load_scene('startscreen') to prevent offline auto-logout");
        return;
    }
    if (g_orig_gui_load_scene) {
        g_orig_gui_load_scene(gui_scene, scene_name);
    }
}

static void __fastcall detour_do_enter_start_logos(void* aces_app) {
    log_msg("Entered detour_do_enter_start_logos(aces_app=0x%llX role=%s)",
            (unsigned long long)(uintptr_t)aces_app, g_role_name);
    if (g_orig_do_enter_start_logos) {
        g_orig_do_enter_start_logos(aces_app);
    }
    if (InterlockedCompareExchange(&g_mission_launch_once, 1, 0) != 0) {
        return;
    }

    if (g_role == ROLE_PEER) {
        if (g_user_id >= 0) {
            *(int64_t*)(g_base + RVA_OVERRIDE_UID) = g_user_id;
        }
        memset((void*)(g_base + RVA_PEER_ROOM_KEY), 0, 21);
        memcpy((void*)(g_base + RVA_PEER_ROOM_KEY), g_room_key, sizeof(g_room_key));
        memset((void*)(g_base + RVA_PEER_NICK), 0, 65);
        if (g_nick[0]) {
            strncpy((char*)(g_base + RVA_PEER_NICK), g_nick, 64);
        }

        alignas(16) uint8_t conn_params[0x100];
        memset(conn_params, 0, sizeof(conn_params));

        SessionParamsCtorFn sp_ctor = (SessionParamsCtorFn)(g_base + RVA_SESSION_PARAMS_CTOR);
        ConnectToHostFn connect_host = (ConnectToHostFn)(g_base + RVA_CONNECT_TO_HOST);

        sp_ctor(conn_params);
        memset(conn_params + 0x08, 0, 40);
        strncpy((char*)(conn_params + 0x08), g_connect_ip, 31);
        memcpy(conn_params + 0x28, &g_port, sizeof(g_port));
        conn_params[0x2A] = 0; // IP string mode
        conn_params[0x30] = 1; // hasNetAddr = 1
        memcpy(conn_params + 0x38, &g_session_id, sizeof(g_session_id));
        memcpy(conn_params + 0xE0, g_room_key, sizeof(g_room_key));

        void* app = *(void**)(g_base + RVA_ACES_APP_PTR);
        if (!app) app = aces_app;
        uint8_t ok = connect_host(app, conn_params);
        InterlockedExchange(&g_peer_connect_result, (LONG)ok);
        InterlockedExchange(&g_peer_connect_called, 1);
        InterlockedExchange(&g_mission_launch_triggered, 1);
        log_msg("Peer connectToHost(%s:%u, sid=%llu, uid=%lld, nick='%s', app=0x%llX) -> %u",
                g_connect_ip, (unsigned)g_port, (unsigned long long)g_session_id,
                (long long)g_user_id, g_nick,
                (unsigned long long)(uintptr_t)app, (unsigned)ok);
    } else if (g_role == ROLE_HOST && g_mission_desc_path[0]) {
        if (g_user_id >= 0) {
            *(int64_t*)(g_base + RVA_OVERRIDE_UID) = g_user_id;
        }
        memset((void*)(g_base + RVA_PEER_NICK), 0, 65);
        if (g_nick[0]) {
            strncpy((char*)(g_base + RVA_PEER_NICK), g_nick, 64);
        }
        alignas(16) uint8_t mis_blk[64];
        memset(mis_blk, 0, sizeof(mis_blk));

        DataBlockCtorEmptyFn blk_ctor_empty = (DataBlockCtorEmptyFn)(g_base + RVA_DATABLOCK_CTOR_EMPTY);
        DataBlockCtorFileFn blk_ctor = (DataBlockCtorFileFn)(g_base + RVA_DATABLOCK_CTOR_FILE);
        DataBlockDtorFn blk_dtor = (DataBlockDtorFn)(g_base + RVA_DATABLOCK_DTOR);
        DblkSaveBinaryFileFn save_bin = (DblkSaveBinaryFileFn)(g_base + RVA_DBLK_SAVE_BINARY_FILE);
        SelectTrainingMissionFn select_training = (SelectTrainingMissionFn)(g_base + RVA_SELECT_TRAINING_MIS);

        log_msg("Loading host mission descriptor '%s' via DataBlock::ctor_file", g_mission_desc_path);
        blk_ctor(mis_blk, g_mission_desc_path, NULL);
        void* shared = NULL;
        memcpy(&shared, mis_blk, sizeof(shared));
        log_msg("DataBlock constructed: shared=0x%llX", (unsigned long long)(uintptr_t)shared);

        char mis_bin_path[MAX_PATH], empty_bin_path[MAX_PATH];
        snprintf(mis_bin_path, sizeof(mis_bin_path), "%s/mission_desc.binblk", g_runtime_dir);
        snprintf(empty_bin_path, sizeof(empty_bin_path), "%s/empty.binblk", g_runtime_dir);

        uint8_t mis_saved = save_bin(mis_blk, mis_bin_path);
        if (mis_saved) {
            FILE* bf = fopen(mis_bin_path, "rb");
            if (bf) {
                g_mis_binblk_len = fread(g_mis_binblk, 1, sizeof(g_mis_binblk), bf);
                fclose(bf);
            }
        }

        alignas(16) uint8_t empty_blk[64];
        memset(empty_blk, 0, sizeof(empty_blk));
        blk_ctor_empty(empty_blk);
        uint8_t empty_saved = save_bin(empty_blk, empty_bin_path);
        blk_dtor(empty_blk);
        if (empty_saved) {
            FILE* bf = fopen(empty_bin_path, "rb");
            if (bf) {
                g_empty_binblk_len = fread(g_empty_binblk, 1, sizeof(g_empty_binblk), bf);
                fclose(bf);
            }
        }
        log_msg("Exported binary BLKs: mis=(ok=%u len=%zu magic=0x%02X) empty=(ok=%u len=%zu magic=0x%02X)",
                (unsigned)mis_saved, g_mis_binblk_len, g_mis_binblk_len ? g_mis_binblk[0] : 0,
                (unsigned)empty_saved, g_empty_binblk_len, g_empty_binblk_len ? g_empty_binblk[0] : 0);

        if (g_respawn_mode) {
            typedef void (__fastcall *LoadConfigsFromVromFn)(void* game_configs);
            void* game_cfg = *(void**)(g_base + RVA_GAME_CONFIGS_PTR);
            if (is_readable_ptr(game_cfg, 0x1E0)) {
                void* empty_blk_ptr = *(void**)((uint8_t*)game_cfg + 0x10);
                void* mod_blk_before = *(void**)((uint8_t*)game_cfg + 0xD0);
                if (mod_blk_before == empty_blk_ptr) {
                    LoadConfigsFromVromFn load_cfgs = (LoadConfigsFromVromFn)(g_base + RVA_LOAD_CONFIGS_FROM_VROM);
                    load_cfgs(game_cfg);
                }
                void* mod_blk_after = *(void**)((uint8_t*)game_cfg + 0xD0);
                log_msg("HOST_VROM_CONFIGS_LOADED cfg=0x%llX empty=0x%llX mod_before=0x%llX mod_after=0x%llX",
                        (unsigned long long)(uintptr_t)game_cfg,
                        (unsigned long long)(uintptr_t)empty_blk_ptr,
                        (unsigned long long)(uintptr_t)mod_blk_before,
                        (unsigned long long)(uintptr_t)mod_blk_after);
            } else {
                log_msg("HOST_VROM_CONFIGS_SKIPPED cfg=0x%llX unreadable",
                        (unsigned long long)(uintptr_t)game_cfg);
            }
        }

        select_training(mis_blk);
        blk_dtor(mis_blk);
        InterlockedExchange(&g_mission_launch_triggered, 1);
        log_msg("Native host launch triggered via select_training_mission");
    } else if (g_mission_desc_path[0]) {
        alignas(16) uint8_t mis_blk[64];
        memset(mis_blk, 0, sizeof(mis_blk));

        DataBlockCtorFileFn blk_ctor = (DataBlockCtorFileFn)(g_base + RVA_DATABLOCK_CTOR_FILE);
        DataBlockDtorFn blk_dtor = (DataBlockDtorFn)(g_base + RVA_DATABLOCK_DTOR);
        SelectMissionFn select_mission = (SelectMissionFn)(g_base + RVA_SELECT_MISSION);
        DoStartFlightFn do_start_flight = (DoStartFlightFn)(g_base + RVA_DO_START_FLIGHT);

        log_msg("Loading mission descriptor '%s' via DataBlock::ctor_file", g_mission_desc_path);
        blk_ctor(mis_blk, g_mission_desc_path, NULL);
        void* shared = NULL;
        memcpy(&shared, mis_blk, sizeof(shared));
        log_msg("DataBlock constructed: shared=0x%llX", (unsigned long long)(uintptr_t)shared);

        select_mission(mis_blk, 0);
        blk_dtor(mis_blk);
        do_start_flight();
        InterlockedExchange(&g_mission_launch_triggered, 1);
        log_msg("Native mission launch triggered via select_mission + do_start_flight");
    }
}

static bool is_readable_ptr(const void* p, size_t sz) {
    if (!p || (uintptr_t)p < 0x10000ULL) return false;
    MEMORY_BASIC_INFORMATION mbi;
    if (!VirtualQuery(p, &mbi, sizeof(mbi))) return false;
    if (mbi.State != MEM_COMMIT) return false;
    if (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) return false;
    uintptr_t end = (uintptr_t)mbi.BaseAddress + mbi.RegionSize;
    return ((uintptr_t)p + sz) <= end;
}

static uint8_t clamp_axis_byte(float v) {
    float mapped = (v * 0.5f + 0.5f) * 255.0f;
    if (mapped < 0.0f) mapped = 0.0f;
    if (mapped > 255.0f) mapped = 255.0f;
    return (uint8_t)mapped;
}

static volatile LONG g_gctrl_first_logged = 0;
static volatile DWORD g_gctrl_first_tick = 0;

static void inject_drive_into_produced_ct(void* unit) {
    if (!unit) return;
    uint8_t* phys = *(uint8_t**)((uint8_t*)unit + OFF_GM_PHYS);
    if (!is_readable_ptr(phys, OFF_PHYS_STEER_F + 0x18)) {
        return;
    }
    DWORD now = GetTickCount();
    if (g_drive_start_tick == 0) {
        g_drive_start_tick = now;
    }
    float el = (float)(now - g_drive_start_tick) / 1000.0f;
    if (el >= g_drive_delay_sec && el < g_drive_delay_sec + g_drive_duration_sec) {
        uint8_t thr_b = clamp_axis_byte(g_drive_throttle);
        uint8_t str_b = clamp_axis_byte(g_drive_steer);
        phys[OFF_PHYS_AXES + 0] = thr_b;
        phys[OFF_PHYS_AXES + 1] = str_b;
        phys[OFF_PHYS_AXES + 2] = 0;
        phys[OFF_PHYS_AXES + 3] = 0;
        phys[OFF_PHYS_AXES + 4] = 0;
        phys[OFF_PHYS_AXES + 5] = 0;
        int8_t cc = 0;
        if (g_drive_throttle > 0.2f) cc = 3;
        else if (g_drive_throttle < -0.2f) cc = -1;
        *(int8_t*)(phys + OFF_PHYS_CRUISE) = cc;
        *(float*)(phys + OFF_PHYS_THROTTLE_F) = g_drive_throttle;
        *(float*)(phys + OFF_PHYS_STEER_F) = g_drive_steer;
        InterlockedIncrement64(&g_drive_ticks_injected);
        if (InterlockedCompareExchange(&g_drive_started_logged, 1, 0) == 0) {
            log_msg("DRIVE_START unit=0x%llX phys=0x%llX throttle=%.2f(0x%02X) steer=%.2f(0x%02X) delay=%.2f dur=%.2f",
                    (unsigned long long)(uintptr_t)unit, (unsigned long long)(uintptr_t)phys,
                    g_drive_throttle, (unsigned)thr_b, g_drive_steer, (unsigned)str_b,
                    g_drive_delay_sec, g_drive_duration_sec);
        }
    } else if (el >= g_drive_delay_sec + g_drive_duration_sec) {
        phys[OFF_PHYS_AXES + 0] = 0x80;
        phys[OFF_PHYS_AXES + 1] = 0x80;
        phys[OFF_PHYS_AXES + 2] = 0xFF;
        phys[OFF_PHYS_AXES + 3] = 0xFF;
        *(int8_t*)(phys + OFF_PHYS_CRUISE) = 0;
        *(float*)(phys + OFF_PHYS_THROTTLE_F) = 0.0f;
        *(float*)(phys + OFF_PHYS_STEER_F) = 0.0f;
        if (InterlockedCompareExchange(&g_drive_ended_logged, 1, 0) == 0) {
            log_msg("DRIVE_END unit=0x%llX ticks=%lld",
                    (unsigned long long)(uintptr_t)unit, (long long)g_drive_ticks_injected);
        }
    }
}

static void inject_fire_into_unit(void* unit) {
    if (!unit || g_fire_delay_sec < 0.0f) return;
    if (!is_readable_ptr(unit, OFF_GM_FIRE_MASK + 8)) return;
    if (g_gctrl_first_tick == 0) return;
    float el = (float)(GetTickCount() - g_gctrl_first_tick) / 1000.0f;
    uint64_t* fire_mask = (uint64_t*)((uint8_t*)unit + OFF_GM_FIRE_MASK);
    if (el >= g_fire_delay_sec && el < g_fire_delay_sec + g_fire_duration_sec) {
        *fire_mask |= 1ULL;
        InterlockedIncrement64(&g_fire_ticks_injected);
        if (InterlockedCompareExchange(&g_fire_started_logged, 1, 0) == 0) {
            log_msg("FIRE_START unit=0x%llX mask=0x%llX delay=%.2f dur=%.2f",
                    (unsigned long long)(uintptr_t)unit,
                    (unsigned long long)*fire_mask,
                    g_fire_delay_sec, g_fire_duration_sec);
        }
    } else if (el >= g_fire_delay_sec + g_fire_duration_sec) {
        *fire_mask &= ~1ULL;
        if (InterlockedCompareExchange(&g_fire_ended_logged, 1, 0) == 0) {
            log_msg("FIRE_END unit=0x%llX ticks=%lld",
                    (unsigned long long)(uintptr_t)unit,
                    (long long)g_fire_ticks_injected);
        }
    }
}

static const char* resolve_dm_part_name(const uint8_t* dm_data, uint32_t part_id, uint32_t part_count) {
    if (!is_readable_ptr(dm_data, 0x2D0) || part_id >= part_count) return "";
    const uint16_t* name_ids = *(const uint16_t* const*)(dm_data + 0x20);
    if (!is_readable_ptr(name_ids, (size_t)(part_id + 1) * sizeof(uint16_t))) return "";
    DasGetPartNameFn get_name = (DasGetPartNameFn)(g_base + RVA_DAS_GET_PART_NAME);
    const char* s = get_name(dm_data, (int)part_id);
    if (!is_readable_ptr(s, 1)) return "";
    return s;
}

static void inspect_unit_dm(const uint8_t* unit, uint32_t* out_total, uint32_t* out_damaged,
                            uint32_t* out_destroyed, char* out_summary, size_t cap) {
    *out_total = 0;
    *out_damaged = 0;
    *out_destroyed = 0;
    if (out_summary && cap > 0) out_summary[0] = '\0';
    if (!is_readable_ptr(unit, OFF_UNIT_DM + 8)) return;
    const uint8_t* dm = *(const uint8_t* const*)(unit + OFF_UNIT_DM);
    if (!is_readable_ptr(dm, 0x890)) return;
    const uint8_t* dm_data = dm + OFF_DM_DATA;
    uint32_t pcount = *(const uint32_t*)(dm_data + OFF_DMDATA_PCOUNT);
    const uint8_t* parts = *(const uint8_t* const*)(dm_data + OFF_DMDATA_PARTS);
    if (pcount == 0 || pcount > 1024 || !is_readable_ptr(parts, (size_t)pcount * 20)) return;
    *out_total = pcount;
    size_t pos = 0;
    for (uint32_t i = 0; i < pcount; ++i) {
        uint16_t hp_fixed = *(const uint16_t*)(parts + (size_t)i * 20);
        if (hp_fixed != 0xFFFFu) {
            (*out_damaged)++;
            if (hp_fixed == 0) (*out_destroyed)++;
            if (out_summary && pos + 64 < cap) {
                const char* pname = resolve_dm_part_name(dm_data, i, pcount);
                int n = snprintf(out_summary + pos, cap - pos, "%s%u:%s=%u",
                                 pos ? "," : "", (unsigned)i,
                                 (pname && pname[0]) ? pname : "?", (unsigned)hp_fixed);
                if (n > 0 && (size_t)n < cap - pos) pos += (size_t)n;
            }
        }
    }
}

static uint8_t __fastcall detour_actor_get_ctrl_id(void* actor) {
    uint8_t cid = g_orig_actor_get_ctrl_id ? g_orig_actor_get_ctrl_id(actor) : 0;
    void* cur_unit = g_cur_gctrl_unit;
    if (g_role == ROLE_PEER && cur_unit != NULL) {
        void* hero = *(void**)(g_base + RVA_LOCAL_HERO_PTR);
        if (cur_unit == hero && (g_drive_throttle != 0.0f || g_drive_steer != 0.0f)) {
            inject_drive_into_produced_ct(cur_unit);
        }
        if (cur_unit == hero && g_fire_ticks_injected > 0 &&
            InterlockedCompareExchange(&g_fire_ct_logged, 1, 0) == 0) {
            uint8_t* phys = *(uint8_t**)((uint8_t*)cur_unit + OFF_GM_PHYS);
            if (is_readable_ptr(phys, OFF_PHYS_THROTTLE_F + 0x20)) {
                log_msg("FIRE_PRODUCED_CT phys=0x%llX trig0=0x%X trig8=0x%X",
                        (unsigned long long)(uintptr_t)phys,
                        *(uint32_t*)(phys + OFF_PHYS_TRIG0),
                        *(uint32_t*)(phys + OFF_PHYS_TRIG8));
            }
        }
    }
    return cid;
}

static void __fastcall detour_ground_update_controls(void* unit, float dt) {
    if (g_role == ROLE_PEER && unit) {
        void* hero = *(void**)(g_base + RVA_LOCAL_HERO_PTR);
        if (InterlockedCompareExchange(&g_gctrl_first_logged, 1, 0) == 0) {
            g_gctrl_first_tick = GetTickCount();
            uint8_t* phys0 = *(uint8_t**)((uint8_t*)unit + OFF_GM_PHYS);
            uint8_t role = *((uint8_t*)unit + 0x58);
            uint8_t cid = *((uint8_t*)unit + 0x60);
            log_msg("GCTRL_FIRST unit=0x%llX hero=0x%llX phys=0x%llX role=%u ctrlId=%u",
                    (unsigned long long)(uintptr_t)unit,
                    (unsigned long long)(uintptr_t)hero,
                    (unsigned long long)(uintptr_t)phys0,
                    (unsigned)role, (unsigned)cid);
        }
        if (unit == hero) {
            if (g_has_aim_target) {
                float* aim_glob = (float*)(g_base + RVA_WORLD_AIM_TARGET);
                aim_glob[0] = g_aim_target[0];
                aim_glob[1] = g_aim_target[1];
                aim_glob[2] = g_aim_target[2];
            }
            inject_fire_into_unit(unit);
        }
        if (!g_actor_vtbl_hooked) {
            uint8_t* phys = *(uint8_t**)((uint8_t*)unit + OFF_GM_PHYS);
            if (is_readable_ptr(phys, 0x10)) {
                uint8_t* actor = phys - *(uint64_t*)(phys + 8);
                if (is_readable_ptr(actor, 8)) {
                    void** vtbl = *(void***)actor;
                    if (is_readable_ptr(vtbl, 14 * sizeof(void*)) &&
                        InterlockedCompareExchange(&g_actor_vtbl_hooked, 1, 0) == 0) {
                        DWORD oldp = 0;
                        if (VirtualProtect(&vtbl[13], sizeof(void*), PAGE_READWRITE, &oldp)) {
                            g_orig_actor_get_ctrl_id = (ActorGetCtrlIdFn)vtbl[13];
                            vtbl[13] = (void*)&detour_actor_get_ctrl_id;
                            DWORD dummy = 0;
                            VirtualProtect(&vtbl[13], sizeof(void*), oldp, &dummy);
                            uintptr_t orig_rva = ((uintptr_t)g_orig_actor_get_ctrl_id >= g_base)
                                ? ((uintptr_t)g_orig_actor_get_ctrl_id - g_base) : 0;
                            log_msg("Hooked actor vtable[13] (+0x68): actor=0x%llX orig=0x%llX (rva=0x%llX)",
                                    (unsigned long long)(uintptr_t)actor,
                                    (unsigned long long)(uintptr_t)g_orig_actor_get_ctrl_id,
                                    (unsigned long long)orig_rva);
                        } else {
                            InterlockedExchange(&g_actor_vtbl_hooked, 0);
                        }
                    }
                }
            }
        }
        g_cur_gctrl_unit = unit;
    }
    if (g_orig_ground_update_controls) {
        g_orig_ground_update_controls(unit, dt);
    }
    g_cur_gctrl_unit = NULL;
}

static void __fastcall detour_send_ground_controls(uint8_t dest, void* unit, uint8_t ctrl_id, void* bs) {
    LONG64 cnt = InterlockedIncrement64(&g_ground_ctrl_tx);
    if (cnt <= 3 && is_readable_ptr(unit, 0x68)) {
        uint8_t role = *((uint8_t*)unit + 0x58);
        uint8_t ucid = *((uint8_t*)unit + 0x60);
        log_msg("TX_0xB08B #%lld dest=%u unit=0x%llX arg_ctrlId=%u unit_role=%u unit_ctrlId=%u",
                (long long)cnt, (unsigned)dest, (unsigned long long)(uintptr_t)unit,
                (unsigned)ctrl_id, (unsigned)role, (unsigned)ucid);
    }
    if (g_orig_send_ground_controls) {
        g_orig_send_ground_controls(dest, unit, ctrl_id, bs);
    }
}

static void __fastcall detour_ground_dispatch_mpi(void* unit, void* msg) {
    if (is_readable_ptr(msg, 0x22)) {
        uint16_t mid = *(uint16_t*)((uint8_t*)msg + 0x20);
        if (mid == 0xB08B) {
            LONG64 cnt = InterlockedIncrement64(&g_ground_mpi_b08b_rx);
            if (cnt <= 3 && is_readable_ptr(unit, 0x68)) {
                uint8_t role = *((uint8_t*)unit + 0x58);
                uint8_t ucid = *((uint8_t*)unit + 0x60);
                log_msg("RX_0xB08B #%lld unit=0x%llX role=%u ctrlId=%u",
                        (long long)cnt, (unsigned long long)(uintptr_t)unit,
                        (unsigned)role, (unsigned)ucid);
            }
        } else if (mid == 0xB08C) {
            LONG64 cnt = InterlockedIncrement64(&g_ground_mpi_b08c_rx);
            if (cnt <= 3 && is_readable_ptr(unit, 0x68)) {
                uint8_t role = *((uint8_t*)unit + 0x58);
                uint8_t ucid = *((uint8_t*)unit + 0x60);
                log_msg("RX_0xB08C #%lld unit=0x%llX role=%u ctrlId=%u",
                        (long long)cnt, (unsigned long long)(uintptr_t)unit,
                        (unsigned)role, (unsigned)ucid);
            }
        } else if (mid == 0xB0A3) {
            LONG64 cnt = InterlockedIncrement64(&g_ground_mpi_b0a3_rx);
            if (cnt <= 3 && is_readable_ptr(unit, 0x68)) {
                uint8_t role = *((uint8_t*)unit + 0x58);
                uint8_t ucid = *((uint8_t*)unit + 0x60);
                log_msg("RX_0xB0A3 #%lld unit=0x%llX role=%u ctrlId=%u",
                        (long long)cnt, (unsigned long long)(uintptr_t)unit,
                        (unsigned)role, (unsigned)ucid);
            }
        } else if (mid == 0xF01B || mid == 0xF01C || mid == 0xF0D6) {
            LONG64 cnt = InterlockedIncrement64(&g_fire_mpi_rx);
            if (g_role == ROLE_HOST && mid == 0xF01B && unit != NULL) {
                uint32_t pcount = *(uint32_t*)(g_base + RVA_PLAYERS_COUNT);
                void** players = *(void***)(g_base + RVA_PLAYERS_ARRAY_PTR);
                if (players && pcount > 1 && pcount <= 256) {
                    uint32_t limit = pcount;
                    if (limit > 1 + (uint32_t)MAX_TRACKED_UNITS) limit = 1 + (uint32_t)MAX_TRACKED_UNITS;
                    for (uint32_t pid = 1; pid < limit; ++pid) {
                        uint8_t* pl = (uint8_t*)players[pid];
                        if (!is_readable_ptr(pl, 0x850)) continue;
                        uint8_t* u = (uint8_t*)(*(uint64_t*)(pl + 0x848) & ~1ULL);
                        if (u == (uint8_t*)unit) {
                            EnterCriticalSection(&g_track_cs);
                            g_tracked_units[pid - 1].shots_fired++;
                            LeaveCriticalSection(&g_track_cs);
                            break;
                        }
                    }
                }
            }
            if (cnt <= 16 && is_readable_ptr(unit, 0x68)) {
                uint8_t role = *((uint8_t*)unit + 0x58);
                log_msg("RX_FIRE_MPI #%lld mid=0x%04X unit=0x%llX role=%u",
                        (long long)cnt, (unsigned)mid,
                        (unsigned long long)(uintptr_t)unit, (unsigned)role);
            }
        }
    }
    if (g_orig_ground_dispatch_mpi) {
        g_orig_ground_dispatch_mpi(unit, msg);
    }
}

static void __fastcall detour_send_ground_models_data(void* player, uint8_t flag, void* list) {
    LONG64 cnt = InterlockedIncrement64(&g_ground_sync_tx);
    if (cnt <= 4) {
        int pid = -1;
        unsigned c8d = 0;
        if (is_readable_ptr(player, 0xCA0)) {
            pid = (int)*((uint8_t*)player + 8);
            c8d = (unsigned)*((uint8_t*)player + 0xC8D);
        }
        log_msg("TX_GROUND_SYNC #%lld player=0x%llX pid=%d flag=%u c8d=%u",
                (long long)cnt, (unsigned long long)(uintptr_t)player, pid, (unsigned)flag, c8d);
    }
    if (g_orig_send_ground_models_data) {
        g_orig_send_ground_models_data(player, flag, list);
    }
}

static void __fastcall detour_recv_ground_models_data(void* bs) {
    LONG64 cnt = InterlockedIncrement64(&g_ground_sync_rx);
    if (cnt <= 4) {
        log_msg("RX_GROUND_SYNC #%lld bs=0x%llX",
                (long long)cnt, (unsigned long long)(uintptr_t)bs);
    }
    if (g_orig_recv_ground_models_data) {
        g_orig_recv_ground_models_data(bs);
    }
}

static void __fastcall detour_landmesh_set_biome_vars(void* self) {
    if (!is_readable_ptr(self, 0xC8) || *(void**)((uint8_t*)self + 0x30) == NULL) {
        LONG64 c = InterlockedIncrement64(&g_landmesh_null_guarded);
        if (c <= 3) {
            log_msg("Guarded LandMesh::setBiomeVars null array (+0x30) #%lld self=0x%llX",
                    (long long)c, (unsigned long long)(uintptr_t)self);
        }
        return;
    }
    if (g_orig_landmesh_set_biome_vars) {
        g_orig_landmesh_set_biome_vars(self);
    }
}

static void __fastcall detour_world_renderer_render(void* self) {
    bool ready = (g_draw_resumed_logged != 0);
    DWORD t0 = g_gctrl_first_tick;
    if (t0 != 0 && (GetTickCount() - t0) >= 1000) {
        uint8_t* hero = *(uint8_t**)(g_base + RVA_LOCAL_HERO_PTR);
        if (is_readable_ptr(hero, 0xA0) && ((*(uint32_t*)(hero + 0x90) & 0x04u) == 0)) {
            ready = true;
        }
    }
    if (!ready) {
        LONG64 cnt = InterlockedIncrement64(&g_draw_skipped_loading);
        if (cnt <= 3) {
            log_msg("Skipped WorldRenderer::render while level/hero loading (#%lld)", (long long)cnt);
        }
        return;
    }
    if (InterlockedCompareExchange(&g_draw_resumed_logged, 1, 0) == 0) {
        log_msg("Hero active & level loaded (skipped %lld 3D frames) -> resuming native DX11 WorldRenderer::render!",
                (long long)g_draw_skipped_loading);
    }
    if (g_orig_world_renderer_render) {
        g_orig_world_renderer_render(self);
    }
}

static void __fastcall detour_on_part_dm_state_changed(void* unit, int part_id, int prev_state, int new_state) {
    LONG64 cnt = InterlockedIncrement64(&g_dm_part_changed_events);
    if (cnt <= 256 && is_readable_ptr(unit, OFF_UNIT_DM + 8)) {
        const uint8_t* u = (const uint8_t*)unit;
        const char* uname = "";
        const uint8_t* uinfo = *(const uint8_t* const*)(u + OFF_UNIT_INFO);
        if (is_readable_ptr(uinfo, 0x18)) {
            const char* cand = *(const char* const*)(uinfo + 0x10);
            if (is_readable_ptr(cand, 1)) uname = cand;
        }
        uint16_t u_uid = *(const uint16_t*)(u + 8) & 0x7FFu;
        const uint8_t* dm = *(const uint8_t* const*)(u + OFF_UNIT_DM);
        const char* pname = "";
        uint16_t hp_fixed = 0xFFFFu;
        if (is_readable_ptr(dm, 0x890) && part_id >= 0) {
            const uint8_t* dm_data = dm + OFF_DM_DATA;
            uint32_t pcount = *(const uint32_t*)(dm_data + OFF_DMDATA_PCOUNT);
            const uint8_t* parts = *(const uint8_t* const*)(dm_data + OFF_DMDATA_PARTS);
            if ((uint32_t)part_id < pcount && pcount <= 1024 && is_readable_ptr(parts, (size_t)pcount * 20)) {
                hp_fixed = *(const uint16_t*)(parts + (size_t)part_id * 20);
                pname = resolve_dm_part_name(dm_data, (uint32_t)part_id, pcount);
            }
        }
        GetMissionTimeFn get_mt = (GetMissionTimeFn)(g_base + RVA_GET_MISSION_TIME);
        float mt = get_mt();
        log_msg("DM_PART_EVENT #%lld mt=%.3f unit='%s' u_uid=%u partId=%d name='%s' prev=%d new=%d hpFixed=%u",
                (long long)cnt, mt, uname, (unsigned)u_uid, part_id, pname, prev_state, new_state, (unsigned)hp_fixed);
    }
    if (g_orig_on_part_dm_state_changed) {
        g_orig_on_part_dm_state_changed(unit, part_id, prev_state, new_state);
    }
}

static void __fastcall detour_do_part_dm_gm_on_hit(uint64_t a1, uint64_t a2, uint64_t a3, uint64_t a4,
                                                  uint64_t a5, uint64_t a6, uint64_t a7, uint64_t a8) {
    LONG64 cnt = InterlockedIncrement64(&g_gm_on_hit_events);
    if (cnt <= 64) {
        const uint8_t* u = (const uint8_t*)(uintptr_t)a1;
        const char* uname = "";
        uint16_t u_uid = 0;
        uint32_t u_flags = 0;
        if (is_readable_ptr(u, OFF_UNIT_INFO + 0x10)) {
            u_uid = *(const uint16_t*)(u + 8) & 0x7FFu;
            u_flags = *(const uint32_t*)(u + 0x90);
            const uint8_t* uinfo = *(const uint8_t* const*)(u + OFF_UNIT_INFO);
            if (is_readable_ptr(uinfo, 0x18)) {
                const char* cand = *(const char* const*)(uinfo + 0x10);
                if (is_readable_ptr(cand, 1)) uname = cand;
            }
        }
        GetMissionTimeFn get_mt = (GetMissionTimeFn)(g_base + RVA_GET_MISSION_TIME);
        float mt = get_mt();
        log_msg("GM_ON_HIT #%lld mt=%.3f unit='%s' u_uid=%u flags=0x%X a4=0x%llX",
                (long long)cnt, mt, uname, (unsigned)u_uid, (unsigned)u_flags, (unsigned long long)a4);
    }
    if (g_orig_do_part_dm_gm_on_hit) {
        g_orig_do_part_dm_gm_on_hit(a1, a2, a3, a4, a5, a6, a7, a8);
    }
}

static void query_mission_settlement(int* out_status, int* out_t1_tickets, int* out_t2_tickets, int* out_time_limit_sec) {
    int status = g_last_mission_status;
    int t1 = g_last_t1_tickets;
    int t2 = g_last_t2_tickets;
    int tl = g_last_time_limit_sec;
    uint8_t* app = *(uint8_t**)(g_base + RVA_ACES_APP_PTR);
    if (is_readable_ptr(app, 0x3E8)) {
        uint8_t* mission = *(uint8_t**)(app + 0x3E0);
        if (is_readable_ptr(mission, 0x900)) {
            int cur_status = *(int32_t*)(mission + 0xF0);
            if (cur_status > 0) {
                status = cur_status;
                tl = (int)*(uint16_t*)(mission + 0x4F8);
                t1 = (int)*(uint16_t*)(mission + 0x750);
                t2 = (int)*(uint16_t*)(mission + 0x890);
                g_last_mission_status = status;
                g_last_t1_tickets = t1;
                g_last_t2_tickets = t2;
                g_last_time_limit_sec = tl;
            }
        }
    }
    if (out_status) *out_status = status;
    if (out_t1_tickets) *out_t1_tickets = t1;
    if (out_t2_tickets) *out_t2_tickets = t2;
    if (out_time_limit_sec) *out_time_limit_sec = tl;
}

static void broadcast_mission_result_0xf055(bool team1_win, bool team2_win) {
    uint8_t* app = *(uint8_t**)(g_base + RVA_ACES_APP_PTR);
    uint8_t* mp  = *(uint8_t**)(g_base + RVA_MP_PTR);
    if (!is_readable_ptr(app, 0x40) || !is_readable_ptr(mp, 0x68) || mp[0x60] == 0) {
        log_msg("HOST_BROADCAST_0xF055 skipped: app=%p mp=%p is_host=%d",
                app, mp, (mp && is_readable_ptr(mp, 0x68)) ? (int)mp[0x60] : -1);
        return;
    }

    alignas(16) uint8_t msg[0xE0];
    alignas(16) uint8_t bs_buf[64];
    ZeroMemory(msg, sizeof(msg));
    ZeroMemory(bs_buf, sizeof(bs_buf));
    uint64_t vtbl_va = (uint64_t)(g_base + RVA_MSG_F055_VTBL);
    void* obj_ptr    = (void*)(app + 0x28);
    uint32_t obj_id  = 0xFFFFFFFFu;
    uint16_t msg_id  = 0xF055u;
    uint8_t  ch_id   = 0xFAu;
    uint32_t bs_pos  = 0u;
    uint32_t bs_cap  = (uint32_t)(sizeof(bs_buf) * 8);
    uint32_t bs_zero = 0u;
    uint8_t* bs_ptr  = bs_buf;
    memcpy(msg + 0x00, &vtbl_va, sizeof(vtbl_va));
    memcpy(msg + 0x08, &obj_ptr, sizeof(obj_ptr));
    memcpy(msg + 0x10, &obj_id, sizeof(obj_id));
    memcpy(msg + 0x20, &msg_id, sizeof(msg_id));
    msg[0x22] = ch_id;
    memcpy(msg + 0x28, &bs_pos, sizeof(bs_pos));   // bit31=0 (non-owning stack buffer)
    memcpy(msg + 0x2C, &bs_cap, sizeof(bs_cap));   // 512 bits >= 0x60 (no heap alloc)
    memcpy(msg + 0x30, &bs_zero, sizeof(bs_zero));
    memcpy(msg + 0x38, &bs_ptr, sizeof(bs_ptr));
    msg[0xD0] = team1_win ? 1u : 0u;
    msg[0xD1] = team2_win ? 1u : 0u;

    typedef void (__fastcall *MsgSerializeFn)(void*);
    typedef void (__fastcall *MpiSendFn)(void*, uint8_t);
    ((MsgSerializeFn)(g_base + RVA_MSG_F055_SERIALIZE))(msg);
    ((MpiSendFn)(g_base + RVA_MPI_SEND))(msg, 0xFFu);

    InterlockedExchange(&g_mp_result_team1_win, team1_win ? 1 : 0);
    InterlockedExchange(&g_mp_result_team2_win, team2_win ? 1 : 0);
    InterlockedIncrement(&g_mp_result_broadcasts);
    log_msg("HOST_BROADCAST_0xF055 mt=%.3f team1=%s team2=%s",
            (double)g_mission_time_last,
            team1_win ? "success" : "fail",
            team2_win ? "success" : "fail");
}

static void write_live_state_json();

static void __fastcall detour_mission_end_finally(void* mission, int status_arg, float debriefing_timer) {
    InterlockedIncrement(&g_mission_end_finally_calls);
    DWORD now = GetTickCount();
    if (g_settle_tick == 0) {
        g_settle_tick = now;
        g_settle_mt = g_mission_time_last;
    }
    float effective_timer = debriefing_timer;
    if (!g_windowed_mode) {
        float min_timer = (g_exit_on_settle_ms >= 0) ? ((float)g_exit_on_settle_ms / 1000.0f + 6.0f) : 30.0f;
        if (effective_timer < min_timer) effective_timer = min_timer;
    }
    if (g_orig_mission_end_finally) {
        g_orig_mission_end_finally(mission, status_arg, effective_timer);
    }
    int st = 0, t1 = -1, t2 = -1, tl = -1;
    query_mission_settlement(&st, &t1, &t2, &tl);
    if (st == 2 || st == 3) {
        InterlockedExchange(&g_settled_mission_status, st);
    }
    log_msg("MISSION_END_FINALLY mt=%.3f role=%d arg=%d status=%d debrief_timer=%.2f(in=%.2f) t1_tickets=%d t2_tickets=%d",
            (double)g_mission_time_last, (int)g_role, status_arg, st,
            (double)effective_timer, (double)debriefing_timer, t1, t2);
    if (g_role == ROLE_HOST && (st == 2 || st == 3) && g_mp_result_broadcasts == 0) {
        broadcast_mission_result_0xf055(st == 2, st == 3);
    }
    if (g_role == ROLE_HOST) {
        write_live_state_json();
    }
}

static void __fastcall detour_mp_on_win_or_fail(void* mp, uint8_t is_fail) {
    InterlockedIncrement(&g_mp_win_or_fail_calls);
    InterlockedExchange(&g_mp_win_or_fail_is_fail, (LONG)is_fail);
    DWORD now = GetTickCount();
    if (g_settle_tick == 0) {
        g_settle_tick = now;
        g_settle_mt = g_mission_time_last;
    }
    int st = 0, t1 = -1, t2 = -1, tl = -1;
    query_mission_settlement(&st, &t1, &t2, &tl);
    log_msg("MP_ON_WIN_OR_FAIL mt=%.3f is_fail=%u status=%d t1_tickets=%d t2_tickets=%d",
            (double)g_mission_time_last, (unsigned)is_fail, st, t1, t2);
    if (g_orig_mp_on_win_or_fail) {
        g_orig_mp_on_win_or_fail(mp, is_fail);
    }
}

static void __fastcall detour_mp_game_over(void* dm, int result_arg) {
    if (g_role == ROLE_HOST) {
        LONG c = InterlockedIncrement(&g_mp_game_over_suppressed);
        if (c <= 5) {
            log_msg("SUPPRESSED mp_game_over #%ld arg=%d at mt=%.3f (authoritative mission triggers enabled)",
                    c, result_arg, (double)g_mission_time_last);
        }
        return;
    }
    if (g_orig_mp_game_over) {
        g_orig_mp_game_over(dm, result_arg);
    }
}

static void __fastcall detour_set_quit_to_debriefing(void* app, uint8_t quit, const char* reason, uint8_t force) {
    if (!g_windowed_mode && quit != 0) {
        LONG c = InterlockedIncrement(&g_quit_to_debriefing_suppressed);
        log_msg("SUPPRESSED setQuitToDebriefing #%ld quit=%u reason='%s' force=%u in headless mode",
                c, (unsigned)quit, reason ? reason : "(null)", (unsigned)force);
        return;
    }
    if (g_windowed_mode && quit != 0) {
        LONG c = InterlockedIncrement(&g_quit_to_debriefing_passed);
        log_msg("PASSTHROUGH setQuitToDebriefing #%ld quit=%u reason='%s' force=%u in windowed mode",
                c, (unsigned)quit, reason ? reason : "(null)", (unsigned)force);
    }
    if (g_orig_set_quit_to_debriefing) {
        g_orig_set_quit_to_debriefing(app, quit, reason, force);
    }
}

static void pace_headless_tick() {
    if (g_windowed_mode || g_tick_hz <= 0 || g_graceful_stop_triggered != 0 || g_qpc_freq.QuadPart <= 0) {
        return;
    }
    LONGLONG period_qpc = g_qpc_freq.QuadPart / (LONGLONG)g_tick_hz;
    if (period_qpc <= 0) return;

    LARGE_INTEGER now_qpc;
    QueryPerformanceCounter(&now_qpc);
    if (g_pace_next_qpc == 0) {
        g_pace_next_qpc = now_qpc.QuadPart + period_qpc;
        return;
    }

    if (now_qpc.QuadPart < g_pace_next_qpc) {
        LONGLONG rem_qpc = g_pace_next_qpc - now_qpc.QuadPart;
        LONGLONG rem_100ns = (rem_qpc * 10000000LL) / g_qpc_freq.QuadPart;
        if (g_pace_timer != NULL) {
            if (rem_100ns >= 2000) {
                LARGE_INTEGER due;
                due.QuadPart = -rem_100ns;
                if (SetWaitableTimer(g_pace_timer, &due, 0, NULL, NULL, FALSE)) {
                    WaitForSingleObject(g_pace_timer, 100);
                }
            }
        } else if (rem_100ns >= 10000) {
            Sleep((DWORD)(rem_100ns / 10000));
        }
    }

    LARGE_INTEGER after_qpc;
    QueryPerformanceCounter(&after_qpc);
    g_pace_next_qpc += period_qpc;
    if (after_qpc.QuadPart > g_pace_next_qpc + 2 * period_qpc) {
        g_pace_next_qpc = after_qpc.QuadPart + period_qpc;
    }
}

static void write_live_state_json();
static void kick_host_player(int target_pid, int64_t target_uid);
static void settle_host_match(int winner_team);
static void write_json_str(FILE* f, const char* s);
static void query_conn_and_unit_counts(int* out_active_clients, int* out_enet_connected,
                                       int* out_observer_active, int* out_residual_units);

static void settle_host_match(int winner_team) {
    if (g_role != ROLE_HOST) return;
    if (g_settled_mission_status != 0) {
        log_msg("HOST_CONTROL_SETTLE skipped: already settled status=%ld", g_settled_mission_status);
        return;
    }
    uint8_t* app = *(uint8_t**)(g_base + RVA_ACES_APP_PTR);
    if (!is_readable_ptr(app, 0x3E8)) {
        log_msg("HOST_CONTROL_SETTLE failed: app unreadable");
        return;
    }
    uint8_t* mission = *(uint8_t**)(app + 0x3E0);
    if (!is_readable_ptr(mission, 0x900)) {
        log_msg("HOST_CONTROL_SETTLE failed: mission unreadable");
        return;
    }
    int end_arg = (winner_team == 2) ? 1 : 2;
    log_msg("HOST_CONTROL_SETTLE winner_team=%d end_arg=%d mt=%.3f",
            winner_team, end_arg, (double)g_mission_time_last);
    detour_mission_end_finally(mission, end_arg, 8.0f);
}

static void poll_host_control_cmd() {
    if (g_role != ROLE_HOST || !g_control_cmd_path[0]) return;
    if (GetFileAttributesA(g_control_cmd_path) == INVALID_FILE_ATTRIBUTES) return;
    char buf[1024];
    size_t n = 0;
    FILE* f = fopen(g_control_cmd_path, "rb");
    if (f) {
        n = fread(buf, 1, sizeof(buf) - 1, f);
        fclose(f);
    }
    buf[n] = '\0';
    DeleteFileA(g_control_cmd_path);
    if (n == 0) return;

    char* line = buf;
    while (line && *line) {
        while (*line == '\r' || *line == '\n' || *line == ' ' || *line == '\t') ++line;
        if (!*line) break;
        char* nl = line;
        while (*nl && *nl != '\r' && *nl != '\n') ++nl;
        char saved = *nl;
        *nl = '\0';
        int kpid = 0;
        long long kuid = 0;
        int settle_team = 0;
        if (sscanf(line, "kick_pid %d", &kpid) == 1 && kpid > 0) {
            kick_host_player(kpid, -1);
        } else if (sscanf(line, "kick_uid %lld", &kuid) == 1 && kuid > 0) {
            kick_host_player(-1, (int64_t)kuid);
        } else if (sscanf(line, "settle %d", &settle_team) == 1 && (settle_team == 1 || settle_team == 2)) {
            settle_host_match(settle_team);
        } else {
            log_msg("HOST_CONTROL_CMD unknown: '%s'", line);
        }
        *nl = saved;
        line = saved ? (nl + 1) : nl;
    }
}

static void kick_host_player(int target_pid, int64_t target_uid) {
    if (g_role != ROLE_HOST) return;
    int found_pid = -1;
    int64_t found_uid = -1;
    int found_cid = -1;

    EnterCriticalSection(&g_host_mp_cs);
    for (int pid = 1; pid < 64; ++pid) {
        if (!g_pid_active[pid]) continue;
        if ((target_pid > 0 && pid == target_pid) ||
            (target_uid > 0 && g_pid_uid[pid] == target_uid)) {
            found_pid = pid;
            found_uid = g_pid_uid[pid];
            found_cid = g_pid_conn_id[pid];
            break;
        }
    }
    LeaveCriticalSection(&g_host_mp_cs);

    if (found_pid <= 0 || found_cid < 0) {
        log_msg("HOST_KICK_MISS target_pid=%d target_uid=%lld", target_pid, (long long)target_uid);
        return;
    }

    uint8_t* mp = *(uint8_t**)(g_base + RVA_MP_PTR);
    if (!is_readable_ptr(mp, 0x250)) {
        log_msg("HOST_KICK_FAIL mp unreadable pid=%d connId=%d", found_pid, found_cid);
        return;
    }
    uint8_t* drv = *(uint8_t**)(mp + 0x248);
    if (!is_readable_ptr(drv, 0x68)) {
        log_msg("HOST_KICK_FAIL drv unreadable pid=%d connId=%d", found_pid, found_cid);
        return;
    }
    uint8_t* host = *(uint8_t**)(drv + 0x60);
    if (!is_readable_ptr(host, 0x40)) {
        log_msg("HOST_KICK_FAIL host unreadable pid=%d connId=%d", found_pid, found_cid);
        return;
    }
    uint8_t* peers = *(uint8_t**)(host + 0x30);
    uint64_t peer_count = *(uint64_t*)(host + 0x38);
    if (!peers || (uint64_t)found_cid >= peer_count) {
        log_msg("HOST_KICK_FAIL connId=%d out of range peer_count=%llu", found_cid, (unsigned long long)peer_count);
        return;
    }
    uint8_t* ep = peers + (uint64_t)found_cid * 0x240;
    if (!is_readable_ptr(ep, 0x40) || *(uint32_t*)(ep + 0x38) != 5u) {
        log_msg("HOST_KICK_FAIL peer not connected pid=%d connId=%d ep=0x%llX",
                found_pid, found_cid, (unsigned long long)(uintptr_t)ep);
        return;
    }
    typedef void (__fastcall *EnetPeerDisconnectFn)(void*, uint32_t);
    ((EnetPeerDisconnectFn)(g_base + RVA_ENET_PEER_DISCONNECT))(ep, 1u);
    InterlockedIncrement(&g_kicks_issued);
    log_msg("HOST_KICK_ISSUED pid=%d uid=%lld connId=%d ep=0x%llX",
            found_pid, (long long)found_uid, found_cid, (unsigned long long)(uintptr_t)ep);
}

static void write_live_state_json() {
    if (g_role != ROLE_HOST || !g_live_state_path[0]) return;
    char tmp_path[MAX_PATH];
    snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", g_live_state_path);
    FILE* f = fopen(tmp_path, "wb");
    if (!f) return;

    int active_clients = 0, enet_conn = 0, obs_conn = 0, res_units = 0;
    query_conn_and_unit_counts(&active_clients, &enet_conn, &obs_conn, &res_units);
    int m_status = 0, t1_tickets = -1, t2_tickets = -1, tl_sec = -1;
    query_mission_settlement(&m_status, &t1_tickets, &t2_tickets, &tl_sec);
    uint8_t* mp_ptr = *(uint8_t**)(g_base + RVA_MP_PTR);
    int mp_state = mp_ptr ? (int)mp_ptr[0x308] : -1;
    char wall_utc[32];
    format_wall_utc(wall_utc, sizeof(wall_utc));

    int64_t pid_uid[64];
    int32_t pid_cid[64];
    uint8_t pid_act[64];
    uint8_t pid_cln[64];
    EnterCriticalSection(&g_host_mp_cs);
    memcpy(pid_uid, g_pid_uid, sizeof(pid_uid));
    memcpy(pid_cid, g_pid_conn_id, sizeof(pid_cid));
    memcpy(pid_act, g_pid_active, sizeof(pid_act));
    memcpy(pid_cln, g_pid_cleaned, sizeof(pid_cln));
    LeaveCriticalSection(&g_host_mp_cs);

    TrackedUnitSummary snap[MAX_TRACKED_UNITS];
    EnterCriticalSection(&g_track_cs);
    memcpy(snap, g_tracked_units, sizeof(snap));
    LeaveCriticalSection(&g_track_cs);

    fprintf(f, "{");
    fprintf(f, "\"wall_utc\":");
    write_json_str(f, wall_utc);
    fprintf(f, ",\"pid\":%lu", (unsigned long)GetCurrentProcessId());
    fprintf(f, ",\"uptime_ms\":%lu", (unsigned long)GetTickCount());
    fprintf(f, ",\"mission_time\":%.4f", (double)g_mission_time_last);
    fprintf(f, ",\"mp_state\":%d", mp_state);
    fprintf(f, ",\"mission_status\":%d", m_status);
    fprintf(f, ",\"settled_mission_status\":%ld", g_settled_mission_status);
    fprintf(f, ",\"team1_tickets\":%d", t1_tickets);
    fprintf(f, ",\"team2_tickets\":%d", t2_tickets);
    fprintf(f, ",\"time_limit_sec\":%d", tl_sec);
    fprintf(f, ",\"active_connected_clients\":%d", active_clients);
    fprintf(f, ",\"enet_connected_peers\":%d", enet_conn);
    fprintf(f, ",\"residual_world_units\":%d", res_units);
    fprintf(f, ",\"disconnect_cleanups\":%ld", g_disconnect_cleanups);
    fprintf(f, ",\"reconnect_reuses\":%ld", g_reconnect_reuses);
    fprintf(f, ",\"kicks_issued\":%ld", g_kicks_issued);
    fprintf(f, ",\"mp_result_broadcasts\":%ld", g_mp_result_broadcasts);
    fprintf(f, ",\"mp_result_team1_win\":%ld", g_mp_result_team1_win);
    fprintf(f, ",\"mp_result_team2_win\":%ld", g_mp_result_team2_win);
    fprintf(f, ",\"settled_auto_exit\":%ld", g_settled_auto_exit);
    fprintf(f, ",\"exception_count\":%ld", g_exception_count);
    fprintf(f, ",\"players\":[");

    bool first = true;
    for (int pid = 1; pid <= MAX_TRACKED_UNITS; ++pid) {
        const TrackedUnitSummary* tu = &snap[pid - 1];
        int64_t uid = (pid_uid[pid] > 0) ? pid_uid[pid] : (tu->valid ? tu->uid : 0);
        if (uid <= 0 && !tu->valid) continue;
        if (!first) fputc(',', f);
        first = false;
        fprintf(f, "{\"pid\":%d,\"uid\":%lld,\"nick\":", pid, (long long)uid);
        write_json_str(f, tu->valid ? tu->nick : "");
        fprintf(f, ",\"army\":%u,\"conn_id\":%d,\"active\":%s,\"cleaned\":%s,\"unit\":",
                tu->valid ? (unsigned)tu->army : 0u,
                (int)pid_cid[pid],
                pid_act[pid] ? "true" : "false",
                pid_cln[pid] ? "true" : "false");
        write_json_str(f, tu->valid ? tu->unit_name : "");
        fprintf(f, ",\"pos\":[%.3f,%.3f,%.3f],\"dm_total_parts\":%u,\"dm_damaged_parts\":%u,\"dm_destroyed_parts\":%u",
                tu->valid ? tu->last_pos[0] : 0.0f,
                tu->valid ? tu->last_pos[1] : 0.0f,
                tu->valid ? tu->last_pos[2] : 0.0f,
                tu->valid ? tu->dm_total_parts : 0u,
                tu->valid ? tu->dm_damaged_parts : 0u,
                tu->valid ? tu->dm_destroyed_parts : 0u);
        fprintf(f, ",\"spawns\":%u,\"deaths\":%u,\"shots_fired\":%u,\"units_used\":[",
                tu->valid ? tu->spawns : 0u,
                tu->valid ? tu->deaths : 0u,
                tu->valid ? tu->shots_fired : 0u);
        if (tu->valid) {
            for (uint8_t ui = 0; ui < tu->units_used_count && ui < 8; ++ui) {
                if (ui > 0) fputc(',', f);
                write_json_str(f, tu->units_used[ui]);
            }
        }
        fprintf(f, "]}");
    }
    fprintf(f, "]}\n");
    fclose(f);
    MoveFileExA(tmp_path, g_live_state_path, MOVEFILE_REPLACE_EXISTING);
}

static DWORD s_last_live_state_tick = 0;

static void maybe_update_host_control(DWORD now, bool launched) {
    if (g_role != ROLE_HOST) return;
    static DWORD s_last_cmd_poll_tick = 0;
    if (s_last_cmd_poll_tick == 0 || (now - s_last_cmd_poll_tick) >= 250) {
        s_last_cmd_poll_tick = now;
        poll_host_control_cmd();
    }
    if (launched && (s_last_live_state_tick == 0 || (now - s_last_live_state_tick) >= 1000)) {
        s_last_live_state_tick = now;
        write_live_state_json();
    }
}

static void __fastcall detour_act_scene(void* self, float dt) {
    g_orig_act_scene(self, dt);
    LONG64 n = InterlockedIncrement64(&g_act_scene_ticks);
    DWORD now = GetTickCount();

    if (g_role == ROLE_LOBBY) {
        if (n == 1 || g_last_act_log_tick == 0 || (now - g_last_act_log_tick) >= 2000) {
            g_last_act_log_tick = now;
            log_msg("lobby acesApp_actScene tick #%lld dt=%.4f dns_redir=%ld vrom_redir=%ld ca_redir=%ld cfg_redir=%ld",
                    (long long)n, dt, g_dns_redirects, g_lobby_vrom_redirects,
                    g_ca_bundle_redirects, g_config_blk_redirects);
        }
        static DWORD s_last_lobby_stop_poll = 0;
        if (g_graceful_stop_flag_path[0] && g_graceful_stop_triggered == 0 &&
            (s_last_lobby_stop_poll == 0 || (now - s_last_lobby_stop_poll) >= 250)) {
            s_last_lobby_stop_poll = now;
            if (GetFileAttributesA(g_graceful_stop_flag_path) != INVALID_FILE_ATTRIBUTES &&
                InterlockedCompareExchange(&g_graceful_stop_triggered, 1, 0) == 0) {
                log_msg("GRACEFUL_STOP flag detected in lobby mode: flushing telemetry and calling native quit_game(0, NULL)");
                append_metrics_sample(true);
                write_report_json();
                if (g_log_file) fflush(g_log_file);
                if (g_orig_quit_game) {
                    g_orig_quit_game(0, NULL);
                }
            }
        }
        return;
    }

    float mt = 0.0f;
    bool launched = g_mission_launch_triggered != 0;
    if (launched) {
        GetMissionTimeFn get_mt = (GetMissionTimeFn)(g_base + RVA_GET_MISSION_TIME);
        mt = get_mt();
        if (InterlockedCompareExchange(&g_mission_time_has_first, 1, 0) == 0 ||
            (g_mission_time_first == 0.0f && mt > 0.0f)) {
            g_mission_time_first = mt;
        }
        g_mission_time_last = mt;

        if (g_last_sample_tick == 0 || (now - g_last_sample_tick) >= 1000) {
            g_last_sample_tick = now;
            LONG idx = g_time_sample_count;
            if (idx < MAX_TIME_SAMPLES) {
                g_time_samples[idx].uptime_ms = now;
                g_time_samples[idx].act_ticks = n;
                g_time_samples[idx].mission_time = mt;
                InterlockedIncrement(&g_time_sample_count);
            }

            uint32_t pcount = *(uint32_t*)(g_base + RVA_PLAYERS_COUNT);
            void** players = *(void***)(g_base + RVA_PLAYERS_ARRAY_PTR);
            if (players && pcount > 1 && pcount <= 256) {
                uint32_t limit = pcount;
                if (limit > 1 + (uint32_t)MAX_TRACKED_UNITS) limit = 1 + (uint32_t)MAX_TRACKED_UNITS;
                for (uint32_t pid = 1; pid < limit; ++pid) {
                    uint8_t* pl = (uint8_t*)players[pid];
                    if (!is_readable_ptr(pl, 0x860)) continue;
                    int64_t uid = *(int64_t*)(pl + 0xB8);
                    if (uid <= 0) continue;
                    char pnick[65];
                    memcpy(pnick, pl + 0xC0, 64);
                    pnick[64] = '\0';
                    uint64_t raw_u = *(uint64_t*)(pl + 0x848);
                    uint8_t* unit = (uint8_t*)(raw_u & ~1ULL);
                    if (!is_readable_ptr(unit, OFF_UNIT_INFO + 0x10)) continue;
                    uint8_t* uinfo = *(uint8_t**)(unit + OFF_UNIT_INFO);
                    const char* uname = "";
                    if (is_readable_ptr(uinfo, 0x18)) {
                        const char* cand = *(const char**)(uinfo + 0x10);
                        if (is_readable_ptr(cand, 1)) uname = cand;
                    }
                    uint16_t u_uid = *(uint16_t*)(unit + 8) & 0x7FFu;
                    uint8_t u_army = unit[OFF_UNIT_ARMY];
                    uint32_t u_flags = *(uint32_t*)(unit + 0x90);
                    uint8_t u_role = *(uint8_t*)(unit + 0x58);
                    uint8_t u_cid = *(uint8_t*)(unit + 0x60);
                    float* tm = (float*)(unit + OFF_UNIT_TM);
                    float px = tm[9], py = tm[10], pz = tm[11];
                    float fx = tm[0], fy = tm[1], fz = tm[2];
                    if (g_role == ROLE_HOST) {
                        float aw0 = 0.0f, aw1 = 0.0f, aw2 = 0.0f;
                        uint32_t atrig0 = 0, atrig8 = 0;
                        if (is_readable_ptr(unit, OFF_GM_PHYS + 8)) {
                            uint8_t* uphys = *(uint8_t**)(unit + OFF_GM_PHYS);
                            if (is_readable_ptr(uphys, 0x2D58)) {
                                atrig0 = *(uint32_t*)(uphys + 0x2CB4);
                                atrig8 = *(uint32_t*)(uphys + 0x2CD4);
                                aw0 = *(float*)(uphys + 0x2D48);
                                aw1 = *(float*)(uphys + 0x2D4C);
                                aw2 = *(float*)(uphys + 0x2D50);
                            }
                        }
                        int32_t crew = 0;
                        uint16_t u_f90 = 0;
                        uint8_t u_1f10 = 0;
                        if (is_readable_ptr(unit, OFF_GM_DAMAGE_MODE + 8)) {
                            u_f90 = *(uint16_t*)(unit + OFF_UNIT_F90);
                            u_1f10 = *(uint8_t*)(unit + 0x1F10);
                            crew = *(int32_t*)(unit + OFF_GM_DAMAGE_MODE);
                        }
                        uint32_t tmask = 0;
                        if (is_readable_ptr(unit, 0x30C8)) {
                            uint8_t* tarr = *(uint8_t**)(unit + 0x30B0);
                            uint32_t tcnt = *(uint32_t*)(unit + 0x30C0);
                            if (tcnt > 32) tcnt = 32;
                            if (tcnt > 0 && is_readable_ptr(tarr, tcnt)) {
                                for (uint32_t ti = 0; ti < tcnt; ++ti) {
                                    if (tarr[ti]) tmask |= (1u << ti);
                                }
                            }
                        }
                        if (pid == 1 && InterlockedCompareExchange(&g_host_weap_dumped, 1, 0) == 0 &&
                            is_readable_ptr(unit, OFF_UNIT_WEAPONS + 8)) {
                            uint8_t* w = *(uint8_t**)(unit + OFF_UNIT_WEAPONS);
                            if (is_readable_ptr(w, 0x1E0)) {
                                uint32_t wcnt = *(uint32_t*)(w + 0x1D8);
                                uint8_t* wlist = *(uint8_t**)(w + 0x1C8);
                                uint32_t lim = wcnt < 8 ? wcnt : 8;
                                if (lim > 0 && is_readable_ptr(wlist, (size_t)lim * 0x3C0)) {
                                    for (uint32_t wi = 0; wi < lim; ++wi) {
                                        uint8_t* e = wlist + (size_t)wi * 0x3C0;
                                        void* gun = *(void**)(e + 0x18);
                                        int grp = (int)*(int16_t*)(e + 0x158);
                                        int bit = (int)*(int16_t*)(e + 0x15A);
                                        unsigned f346 = (unsigned)e[0x346];
                                        log_msg("HOST_WEAP[%u/%u] grp=%d bit=%d gun=0x%llX flag346=%u",
                                                (unsigned)wi, (unsigned)wcnt, grp, bit,
                                                (unsigned long long)(uintptr_t)gun, f346);
                                    }
                                }
                            }
                        }
                        log_msg("TANK_STATE mt=%.3f pid=%u uid=%lld army=%u nick='%s' unit='%s' u_uid=%u flags=0x%X role=%u ctrlId=%u pos=(%.3f,%.3f,%.3f) fwd=(%.3f,%.3f,%.3f) awish=(%.2f,%.2f,%.2f) atrig=(0x%X,0x%X) crew=%d f90=%u u1f10=%u tmask=0x%X",
                                mt, (unsigned)pid, (long long)uid, (unsigned)u_army, pnick, uname, (unsigned)u_uid, (unsigned)u_flags,
                                (unsigned)u_role, (unsigned)u_cid,
                                px, py, pz, fx, fy, fz,
                                aw0, aw1, aw2, (unsigned)atrig0, (unsigned)atrig8,
                                (int)crew, (unsigned)u_f90, (unsigned)u_1f10, (unsigned)tmask);
                    } else {
                        log_msg("TANK_STATE mt=%.3f pid=%u uid=%lld army=%u nick='%s' unit='%s' u_uid=%u flags=0x%X role=%u ctrlId=%u pos=(%.3f,%.3f,%.3f) fwd=(%.3f,%.3f,%.3f)",
                                mt, (unsigned)pid, (long long)uid, (unsigned)u_army, pnick, uname, (unsigned)u_uid, (unsigned)u_flags,
                                (unsigned)u_role, (unsigned)u_cid,
                                px, py, pz, fx, fy, fz);
                    }

                    uint32_t dm_tot = 0, dm_dmg = 0, dm_dead = 0;
                    char dm_buf[2048];
                    dm_buf[0] = '\0';
                    inspect_unit_dm(unit, &dm_tot, &dm_dmg, &dm_dead, dm_buf, sizeof(dm_buf));
                    if (dm_dmg > 0 || (u_flags & 0x10u) != 0) {
                        log_msg("DM_STATE mt=%.3f pid=%u unit='%s' u_uid=%u flags=0x%X total=%u damaged=%u destroyed=%u parts=[%s]",
                                mt, (unsigned)pid, uname, (unsigned)u_uid, (unsigned)u_flags,
                                (unsigned)dm_tot, (unsigned)dm_dmg, (unsigned)dm_dead, dm_buf);
                    }

                    uint32_t slot = pid - 1;
                    EnterCriticalSection(&g_track_cs);
                    TrackedUnitSummary* tu = &g_tracked_units[slot];
                    if (!tu->valid) {
                        tu->valid = true;
                        tu->pid = pid;
                        tu->army = u_army;
                        tu->uid = uid;
                        strncpy(tu->nick, pnick, sizeof(tu->nick) - 1);
                        tu->nick[sizeof(tu->nick) - 1] = '\0';
                        strncpy(tu->unit_name, uname, sizeof(tu->unit_name) - 1);
                        tu->unit_name[sizeof(tu->unit_name) - 1] = '\0';
                        tu->u_uid = u_uid;
                        tu->first_mt = mt;
                        tu->first_pos[0] = px; tu->first_pos[1] = py; tu->first_pos[2] = pz;
                    } else if (uname[0] && strcmp(tu->unit_name, uname) != 0) {
                        strncpy(tu->unit_name, uname, sizeof(tu->unit_name) - 1);
                        tu->unit_name[sizeof(tu->unit_name) - 1] = '\0';
                        tu->u_uid = u_uid;
                    }
                    tu->army = u_army;
                    tu->last_mt = mt;
                    tu->last_pos[0] = px; tu->last_pos[1] = py; tu->last_pos[2] = pz;
                    tu->last_fwd[0] = fx; tu->last_fwd[1] = fy; tu->last_fwd[2] = fz;
                    tu->sample_count++;
                    tu->last_flags = u_flags;
                    {
                        bool is_alive_unit = ((u_flags & 0x04u) == 0 && (u_flags & 0x10u) == 0 &&
                                              (u_flags & 0x8000000u) == 0 && u_role == 5);
                        if (is_alive_unit && !tu->prev_alive) {
                            tu->spawns++;
                        } else if (!is_alive_unit && tu->prev_alive &&
                                   ((u_flags & 0x8000000u) != 0 || (u_flags & 0x10u) != 0)) {
                            tu->deaths++;
                        }
                        tu->prev_alive = is_alive_unit ? 1 : 0;
                        if (is_alive_unit && uname[0] && tu->units_used_count < 8) {
                            bool seen_u = false;
                            for (uint8_t ui = 0; ui < tu->units_used_count; ++ui) {
                                if (strcmp(tu->units_used[ui], uname) == 0) {
                                    seen_u = true;
                                    break;
                                }
                            }
                            if (!seen_u) {
                                strncpy(tu->units_used[tu->units_used_count], uname, 63);
                                tu->units_used[tu->units_used_count][63] = '\0';
                                tu->units_used_count++;
                            }
                        }
                    }
                    tu->dm_total_parts = dm_tot;
                    tu->dm_damaged_parts = dm_dmg;
                    tu->dm_destroyed_parts = dm_dead;
                    strncpy(tu->dm_damaged_summary, dm_buf, sizeof(tu->dm_damaged_summary) - 1);
                    tu->dm_damaged_summary[sizeof(tu->dm_damaged_summary) - 1] = '\0';
                    LeaveCriticalSection(&g_track_cs);
                }
            }
        }
    }

    if (g_role == ROLE_HOST && launched && mt > 0.2f) {
        uint8_t* mp = *(uint8_t**)(g_base + RVA_MP_PTR);
        if (mp && mp[0x60] == 1 && mp[0x308] < 5 &&
            InterlockedCompareExchange(&g_host_mp_state_promoted, 1, 0) == 0) {
            MpVarOnChangeFn on_chg = (MpVarOnChangeFn)(g_base + RVA_MPVAR_ON_CHANGE);
            uint32_t pcount = *(uint32_t*)(g_base + RVA_PLAYERS_COUNT);
            void** players = *(void***)(g_base + RVA_PLAYERS_ARRAY_PTR);
            if (pcount > 0 && players && players[0]) {
                uint8_t* p0 = (uint8_t*)players[0];
                uint32_t f2 = *(uint32_t*)(p0 + 0x1D8);
                uint32_t nf2 = f2 & ~0x40u;
                if (nf2 != f2) {
                    on_chg(p0 + 0x1B8, p0, &nf2);
                    *(uint32_t*)(p0 + 0x1D8) = nf2;
                }
                *(uint32_t*)(p0 + 0x90) |= 0x100u;
                MPlayerSetStateFn set_player_state = (MPlayerSetStateFn)(g_base + RVA_MPLAYER_SET_STATE);
                set_player_state(p0, 0);
                MPlayerSetTeamFn set_player_team = (MPlayerSetTeamFn)(g_base + RVA_MPLAYER_SET_TEAM);
                set_player_team(p0, 0, "wt_aces_headless_host_placeholder");
                UnitSetDelayedFn set_delayed0 = (UnitSetDelayedFn)(g_base + RVA_UNIT_SET_DELAYED);
                uint8_t* u0 = (uint8_t*)(*(uint64_t*)(p0 + 0x848) & ~1ULL);
                if (is_readable_ptr(u0, 0x100) && ((*(uint32_t*)(u0 + 0x90) & 0x04u) == 0)) {
                    set_delayed0(u0, 1);
                }
                log_msg("Cleared Host placeholder pid:0 (NOT_EXISTS, cleared justJoined) before promoting mp_state");
            }

            uint8_t iso_before = mp[0x69];
            uint8_t f62 = mp[0x62];
            uint32_t f404 = *(uint32_t*)(mp + 0x404);
            mp[0x69] = 0;
            uint8_t prev = mp[0x308];
            uint8_t next = 7;
            mp[0x310] = prev;
            on_chg(mp + 0x2E8, mp, &next);
            mp[0x308] = next;
            if (g_respawn_mode) {
                float wait_elapsed = 200.0f;
                on_chg(mp + 0xB8, mp, &wait_elapsed);
                *(float*)(mp + 0xD8) = wait_elapsed;
                log_msg("Set Host mp+0xD8 respawn wait elapsed -> %.1f via MpVar (respawn_mode)", (double)wait_elapsed);
            }
            log_msg("Promoted Host mp_state %u -> 7 (IN_FLIGHT) via MpVar at mission_time=%.3f (isolatedMode:%u->0 mp62=%u mp404=%u)",
                    (unsigned)prev, mt, (unsigned)iso_before, (unsigned)f62, (unsigned)f404);
            uint8_t* app = *(uint8_t**)(g_base + RVA_ACES_APP_PTR);
            if (is_readable_ptr(app, 0x5A0)) {
                void* dm = *(void**)(app + 0x598);
                if (is_readable_ptr(dm, 0x180)) {
                    DeclMissionOnFlightStartFn on_fs = (DeclMissionOnFlightStartFn)(g_base + RVA_DECL_MISSION_ON_FLIGHT_START);
                    on_fs(dm);
                    log_msg("Called DeclMission::onFlightStart(dm=0x%llX) at mt=%.3f",
                            (unsigned long long)(uintptr_t)dm, (double)mt);
                }
            }
        }

        if (g_host_mp_state_promoted) {
            uint32_t pcount = *(uint32_t*)(g_base + RVA_PLAYERS_COUNT);
            void** players = *(void***)(g_base + RVA_PLAYERS_ARRAY_PTR);
            if (players && pcount > 1 && pcount <= 256) {
                UnitSetDelayedFn set_delayed = (UnitSetDelayedFn)(g_base + RVA_UNIT_SET_DELAYED);
                UnitInitRoleFn init_role = (UnitInitRoleFn)(g_base + RVA_UNIT_INIT_ROLE);
                MPlayerSetStateFn set_player_state = (MPlayerSetStateFn)(g_base + RVA_MPLAYER_SET_STATE);
                uint32_t limit = pcount;
                if (limit > 1 + (uint32_t)MAX_TRACKED_UNITS) limit = 1 + (uint32_t)MAX_TRACKED_UNITS;
                for (uint32_t pid = 1; pid < limit; ++pid) {
                    uint8_t* pl = (uint8_t*)players[pid];
                    if (!is_readable_ptr(pl, 0x860)) continue;
                    int64_t uid = *(int64_t*)(pl + 0xB8);
                    if (uid <= 0) continue;
                    uint8_t slot_active = 0;
                    uint8_t slot_cleaned = 0;
                    DWORD slot_dc_tick = 0;
                    if (pid < 64) {
                        EnterCriticalSection(&g_host_mp_cs);
                        slot_active = g_pid_active[pid];
                        slot_cleaned = g_pid_cleaned[pid];
                        slot_dc_tick = g_pid_disconnect_tick[pid];
                        LeaveCriticalSection(&g_host_mp_cs);
                    }
                    uint8_t* u = (uint8_t*)(*(uint64_t*)(pl + 0x848) & ~1ULL);

                    // Disconnect cleanup branch: hide/deactivate unit and reset player state after grace period
                    if (g_disconnect_cleanup_ms >= 0 && pid < 64 && !slot_active && !slot_cleaned &&
                        slot_dc_tick != 0 && (now - slot_dc_tick) >= (DWORD)g_disconnect_cleanup_ms) {
                        if (is_readable_ptr(u, OFF_UNIT_INFO + 0x10) && ((*(uint32_t*)(u + 0x90) & 0x04u) == 0)) {
                            set_delayed(u, 1);
                        }
                        set_player_state(pl, 0);
                        *(uint32_t*)(pl + 0x90) &= ~0x100u;
                        EnterCriticalSection(&g_host_mp_cs);
                        bool still_off = !g_pid_active[pid];
                        if (still_off) {
                            g_pid_cleaned[pid] = 1;
                            g_host_unit_role_inited_ptr[pid] = NULL;
                            g_host_unit_dmode_inited_ptr[pid] = NULL;
                            g_pid_last_pstate[pid] = 0;
                        }
                        LeaveCriticalSection(&g_host_mp_cs);
                        if (still_off) {
                            InterlockedIncrement(&g_disconnect_cleanups);
                            log_msg("Host DISCONNECT_CLEANUP pid=%u uid=%lld unit=0x%llX delayed->1 state->NOT_EXISTS",
                                    (unsigned)pid, (long long)uid, (unsigned long long)(uintptr_t)u);
                        }
                        continue;
                    }

                    uint32_t pstate = *(uint32_t*)(pl + 0x780);
                    if (g_respawn_mode && pid < 64 && slot_active && pstate != g_pid_last_pstate[pid]) {
                        log_msg("HOST_PSTATE_CHG pid=%u uid=%lld army=%u pstate:%u->%u unit=0x%llX",
                                (unsigned)pid, (long long)uid, (unsigned)g_pid_army[pid],
                                (unsigned)g_pid_last_pstate[pid], (unsigned)pstate,
                                (unsigned long long)(uintptr_t)u);
                        g_pid_last_pstate[pid] = pstate;
                    }
                    if (g_respawn_mode && g_econ_url[0] && pid < 64 && slot_active && (pstate == 6 || pstate == 7) && !g_pid_econ_sent[pid]) {
                        int32_t cid = -1;
                        EnterCriticalSection(&g_host_mp_cs);
                        cid = g_pid_conn_id[pid];
                        LeaveCriticalSection(&g_host_mp_cs);
                        uint8_t* emp = *(uint8_t**)(g_base + RVA_MP_PTR);
                        void* drv = (emp && is_readable_ptr(emp, 0x260)) ? *(void**)(emp + 0x248) : NULL;
                        if (cid >= 0 && drv) {
                            uint8_t econ_pkt[32768];
                            size_t econ_len = 0;
                            bool fetched = http_get_local_bytes(g_econ_url, (uint64_t)uid, econ_pkt, sizeof(econ_pkt), &econ_len);
                            uint8_t send_ok = 0;
                            if (fetched && econ_len > 0) {
                                EnetDriverSendFn drv_send = (EnetDriverSendFn)(g_base + RVA_ENET_DRIVER_SEND);
                                ByteSlice es_slice = {econ_pkt, (uint64_t)econ_len};
                                send_ok = drv_send(drv, &es_slice, 2, 2, 0, (uint16_t)cid, 0, 0);
                            }
                            g_pid_econ_sent[pid] = 1;
                            PropsFlushFullFn flush_props = (PropsFlushFullFn)(g_base + RVA_PROPS_FLUSH_FULL);
                            flush_props((int32_t)cid, 0);
                            log_msg("HOST_ECON_SENT pid=%u uid=%lld connId=%d fetched=%d bytes=%zu send_ok=%u url='%s'",
                                    (unsigned)pid, (long long)uid, (int)cid, fetched ? 1 : 0, econ_len, (unsigned)send_ok, g_econ_url);
                        }
                    }
                    if (g_respawn_mode && pid < 64 && slot_active) {
                        uint8_t do_leave = 0;
                        EnterCriticalSection(&g_host_mp_cs);
                        if (g_pid_leave_req[pid]) {
                            g_pid_leave_req[pid] = 0;
                            do_leave = 1;
                        }
                        LeaveCriticalSection(&g_host_mp_cs);
                        if (do_leave) {
                            log_msg("HOST_PROCESS_LEAVE_MP pid=%u uid=%lld -> disconnecting peer",
                                    (unsigned)pid, (long long)uid);
                            kick_host_player((int)pid, -1);
                            continue;
                        }
                        PendingVehicleChange req;
                        ZeroMemory(&req, sizeof(req));
                        req.resp_base_id = -1;
                        EnterCriticalSection(&g_host_mp_cs);
                        if (g_pid_veh_req[pid].pending) {
                            req = g_pid_veh_req[pid];
                            g_pid_veh_req[pid].pending = false;
                        }
                        LeaveCriticalSection(&g_host_mp_cs);
                        if (req.pending) {
                            uint8_t cu_ok = 0;
                            int cu_err = -1;
                            int32_t chosen_base = req.resp_base_id;
                            if (chosen_base < 0) {
                                uint8_t* app = *(uint8_t**)(g_base + RVA_ACES_APP_PTR);
                                uint8_t* dm = is_readable_ptr(app, 0x3E8) ? *(uint8_t**)(app + 0x3E0) : NULL;
                                uint8_t u_army = is_readable_ptr(u, OFF_UNIT_ARMY + 4) ? u[OFF_UNIT_ARMY] : g_pid_army[pid];
                                if (is_readable_ptr(dm, 0x130)) {
                                    uint32_t bcnt = *(uint32_t*)(dm + 0x128);
                                    uint8_t** barr = *(uint8_t***)(dm + 0x118);
                                    if (barr && bcnt <= 256) {
                                        for (uint32_t bi = 0; bi < bcnt; ++bi) {
                                            uint8_t* b = barr[bi];
                                            if (!is_readable_ptr(b, 0x248)) continue;
                                            if ((*(uint16_t*)(b + 0x52) & 0x12u) != 0) continue;
                                            if (*(uint32_t*)(b + 0x70) == 0) continue;
                                            if (*(int32_t*)(b + 0x244) < 0) continue;
                                            if (b[0x50] == u_army || b[0x1C0] != 0) {
                                                chosen_base = (int32_t)bi;
                                                break;
                                            }
                                        }
                                    }
                                }
                            }
                            if (chosen_base >= 0) {
                                *(int32_t*)(pl + OFF_MPLAYER_RESPAWN_BASE) = chosen_base;
                            }
                            if (is_readable_ptr(u, OFF_UNIT_INFO + 0x10)) {
                                CaParamsCtorFn ca_ctor = (CaParamsCtorFn)(g_base + RVA_CA_PARAMS_CTOR);
                                CaParamsDtorFn ca_dtor = (CaParamsDtorFn)(g_base + RVA_CA_PARAMS_DTOR);
                                CaParamsEqFn ca_eq = (CaParamsEqFn)(g_base + RVA_CA_PARAMS_EQ);
                                UnitChangeUnitFn unit_change = (UnitChangeUnitFn)(g_base + RVA_UNIT_CHANGE_UNIT);
                                UnitChangeAsyncFn unit_change_async = (UnitChangeAsyncFn)(g_base + RVA_UNIT_CHANGE_ASYNC);

                                char ca_veh_path[128];
                                snprintf(ca_veh_path, sizeof(ca_veh_path), "%s", req.vehicle);
                                IsUnitHasTagFn has_tag = (IsUnitHasTagFn)(g_base + RVA_IS_UNIT_HAS_TAG);
                                uint8_t tag_tank = has_tag(ca_veh_path, "tank");
                                uint8_t tag_air  = has_tag(ca_veh_path, "air");
                                log_msg("HOST_VEH_TAGS veh='%s' tank=%u air=%u", ca_veh_path, (unsigned)tag_tank, (unsigned)tag_air);
                                uint8_t ca_params[0x240];
                                ZeroMemory(ca_params, sizeof(ca_params));
                                ca_ctor(ca_params);
                                *(char**)(ca_params + 0x50) = stdmem_strdup(ca_veh_path);
                                *(char**)(ca_params + 0x58) = stdmem_strdup(req.preset);
                                *(char**)(ca_params + 0x60) = stdmem_strdup(req.skin);
                                if (req.bullets_bits > 0) {
                                    DagorBitStream bbs;
                                    bbs.bits_used = req.bullets_bits;
                                    bbs.alloc_bits = (uint32_t)(sizeof(req.bullets_raw) * 8u);
                                    bbs.read_offset = 0;
                                    bbs.pad0 = 0;
                                    bbs.data = req.bullets_raw;
                                    bbs.alloc = *(void**)(g_base + RVA_STDMEM_PTR);
                                    DeserializeBulletsFn deser_bul = (DeserializeBulletsFn)(g_base + RVA_DESERIALIZE_BULLETS);
                                    uint8_t bul_ok = deser_bul(&bbs, ca_params + 0x190);
                                    uint8_t* b_beg = *(uint8_t**)(ca_params + 0x190);
                                    uint8_t* b_end = *(uint8_t**)(ca_params + 0x198);
                                    uint32_t nslots = 0;
                                    char bsummary[384] = {0};
                                    size_t bpos = 0;
                                    if (bul_ok && b_beg && b_end > b_beg) {
                                        size_t diff = (size_t)(b_end - b_beg);
                                        nslots = (uint32_t)(diff / 0x18u);
                                        if (nslots > 16) nslots = 16;
                                        NameMapHashFn nm_hash = (NameMapHashFn)(g_base + RVA_NAMEMAP_STR_HASH);
                                        NameMapAddFn nm_add = (NameMapAddFn)(g_base + RVA_NAMEMAP_ADD_ID);
                                        for (uint32_t si = 0; si < nslots; ++si) {
                                            uint8_t* sl = b_beg + (size_t)si * 0x18u;
                                            const char* wname = *(const char**)(sl + 0x00);
                                            const char* bname = *(const char**)(sl + 0x08);
                                            uint16_t bcnt = *(const uint16_t*)(sl + 0x10);
                                            if (bname && bname[0]) {
                                                size_t blen = strlen(bname);
                                                uint32_t h = nm_hash(bname, blen);
                                                nm_add(ca_params + 0xF0, bname, blen, h);
                                            }
                                            if (bpos + 64 < sizeof(bsummary)) {
                                                int wn = snprintf(bsummary + bpos, sizeof(bsummary) - bpos,
                                                                  "%s%s:%s=%u", si ? "," : "",
                                                                  wname ? wname : "", bname ? bname : "", (unsigned)bcnt);
                                                if (wn > 0) bpos += (size_t)wn;
                                            }
                                        }
                                    }
                                    log_msg("HOST_VEH_BULLETS pid=%u ok=%u bits=%u slots=%u [%s]",
                                            (unsigned)pid, (unsigned)bul_ok, (unsigned)req.bullets_bits,
                                            (unsigned)nslots, bsummary);
                                }
                                if (g_respawn_mode && g_econ_url[0] && uid > 0 && req.vehicle[0]) {
                                    char mods_pq[384];
                                    snprintf(mods_pq, sizeof(mods_pq),
                                             "/api/internal/unit-mods?uid=%lld&unit=%s",
                                             (long long)uid, req.vehicle);
                                    uint8_t mods_buf[16384];
                                    size_t mods_len = 0;
                                    bool mods_ok = http_get_local_path(g_econ_url, mods_pq, mods_buf, sizeof(mods_buf) - 1, &mods_len, true);
                                    uint32_t mods_added = 0;
                                    char msample[256] = {0};
                                    size_t mspos = 0;
                                    if (mods_ok && mods_len > 0) {
                                        mods_buf[mods_len] = '\0';
                                        NameMapHashFn nm_hash = (NameMapHashFn)(g_base + RVA_NAMEMAP_STR_HASH);
                                        NameMapAddFn nm_add = (NameMapAddFn)(g_base + RVA_NAMEMAP_ADD_ID);
                                        char* line = (char*)mods_buf;
                                        while (line && *line) {
                                            char* end = line;
                                            while (*end && *end != '\r' && *end != '\n') ++end;
                                            char saved = *end;
                                            *end = '\0';
                                            if (line[0]) {
                                                size_t mlen = strlen(line);
                                                uint32_t h = nm_hash(line, mlen);
                                                nm_add(ca_params + 0xF0, line, mlen, h);
                                                mods_added++;
                                                if (mspos + 48 < sizeof(msample)) {
                                                    int wn = snprintf(msample + mspos, sizeof(msample) - mspos,
                                                                      "%s%s", (mods_added > 1) ? "," : "", line);
                                                    if (wn > 0) mspos += (size_t)wn;
                                                }
                                            }
                                            if (saved == '\0') break;
                                            line = end + 1;
                                            while (*line == '\r' || *line == '\n') ++line;
                                        }
                                    }
                                    log_msg("HOST_VEH_MODS pid=%u uid=%lld veh='%s' ok=%u count=%u sample='%s'",
                                            (unsigned)pid, (long long)uid, req.vehicle,
                                            mods_ok ? 1u : 0u, (unsigned)mods_added, msample);
                                }
                                *(uint32_t*)(ca_params + 0xD0) = 0x10u;
                                uint8_t* old_p = *(uint8_t**)(u + OFF_UNIT_CA_PARAMS);
                                if (is_readable_ptr(old_p, 0xF0)) {
                                    *(float*)(ca_params + 0xD8) = *(float*)(old_p + 0xD8);
                                    *(uint16_t*)(ca_params + 0xE8) = *(uint16_t*)(old_p + 0xE8);
                                    *(uint8_t*)(ca_params + 0xEA) = *(uint8_t*)(old_p + 0xEA);
                                    if (ca_eq(old_p, ca_params)) {
                                        (*(uint16_t*)(ca_params + 0xE8))++;
                                    }
                                }
                                cu_ok = unit_change(u, ca_params, 0);
                                cu_err = 0;
                                if (cu_ok) {
                                    uint8_t sync_flag = *(uint8_t*)(g_base + RVA_UNIT_CHANGE_SYNC_FLAG);
                                    unit_change_async(u, &cu_err, (uint8_t)(sync_flag ^ 1u));
                                }
                                ca_dtor(ca_params);
                            }
                            uint8_t ack_buf[512];
                            size_t ack_len = build_vehicle_select_ack(
                                ack_buf, sizeof(ack_buf), req.vehicle, req.preset, req.crew_id, 0
                            );
                            uint8_t ack_ok = 0;
                            uint8_t* emp = *(uint8_t**)(g_base + RVA_MP_PTR);
                            void* drv = (emp && is_readable_ptr(emp, 0x260)) ? *(void**)(emp + 0x248) : NULL;
                            if (drv && ack_len > 0) {
                                EnetDriverSendFn drv_send = (EnetDriverSendFn)(g_base + RVA_ENET_DRIVER_SEND);
                                ByteSlice ack_slice = {ack_buf, (uint64_t)ack_len};
                                ack_ok = drv_send(drv, &ack_slice, 2, 2, 0, req.conn_id, 0, 0);
                            }
                            log_msg("HOST_VEH_CHANGE pid=%u uid=%lld unit=0x%llX veh='%s' preset='%s' crew=%u resp_base=%d->%d cu_ok=%u cu_err=%d ack_bytes=%zu ack_ok=%u",
                                    (unsigned)pid, (long long)uid, (unsigned long long)(uintptr_t)u,
                                    req.vehicle, req.preset, (unsigned)req.crew_id,
                                    (int)req.resp_base_id, (int)chosen_base,
                                    (unsigned)cu_ok, cu_err, ack_len, (unsigned)ack_ok);
                        }
                    }
                    if (!slot_active || pstate != 7) continue;
                    if (!is_readable_ptr(u, OFF_UNIT_INFO + 0x10)) continue;
                    if (!g_respawn_mode && (*(uint32_t*)(u + 0x90) & 0x04u) != 0) {
                        set_delayed(u, 0);
                        log_msg("Host activated player unit: pid=%u uid=%lld unit=0x%llX flags_after=0x%X",
                                (unsigned)pid, (long long)uid,
                                (unsigned long long)(uintptr_t)u,
                                *(uint32_t*)(u + 0x90));
                    }
                    if (g_respawn_mode && (*(uint32_t*)(u + 0x90) & 0x04u) != 0) continue;
                    if (u[0x58] != 5 && pid < 64 && g_host_unit_role_inited_ptr[pid] != (void*)u) {
                        uint8_t role_before = u[0x58];
                        uint32_t pl_f = *(uint32_t*)(pl + 0x90);
                        uint32_t pl_f2 = *(uint32_t*)(pl + 0x1D8);
                        uint8_t g_flg = *(uint8_t*)(g_base + RVA_GLOBAL_FORCE_LOCAL_ROLE);
                        int16_t u_pid = *(int16_t*)(u + OFF_UNIT_U1018);
                        void* u_pl = *(void**)(u + OFF_UNIT_OWNER_PLAYER);
                        init_role(u + 0x50);
                        uint8_t role_after = u[0x58];
                        g_host_unit_role_inited_ptr[pid] = (void*)u;
                        log_msg("Host Unit::initRole pid=%u uid=%lld unit=0x%llX role:%u->%u pl_flags=0x%X pl_flags2=0x%X g_force_local=%u u_pid=%d u_pl=0x%llX c8d=%u",
                                (unsigned)pid, (long long)uid,
                                (unsigned long long)(uintptr_t)u,
                                (unsigned)role_before, (unsigned)role_after,
                                pl_f, pl_f2, (unsigned)g_flg, (int)u_pid,
                                (unsigned long long)(uintptr_t)u_pl,
                                (unsigned)*(uint8_t*)(pl + 0xC8D));
                    }
                    if (u[0x58] == 5 && pid < 64 && g_host_unit_dmode_inited_ptr[pid] != (void*)u && is_readable_ptr(u, OFF_GM_DAMAGE_MODE + 8)) {
                        int32_t dm_before = *(int32_t*)(u + OFF_GM_DAMAGE_MODE);
                        if (dm_before != 4) {
                            GmSetDamageModeFn set_dmg_mode = (GmSetDamageModeFn)(g_base + RVA_GM_SET_DAMAGE_MODE);
                            set_dmg_mode(u, 4, 1);
                        }
                        int32_t dm_after = *(int32_t*)(u + OFF_GM_DAMAGE_MODE);
                        g_host_unit_dmode_inited_ptr[pid] = (void*)u;
                        log_msg("Host GroundModel::setDamageMode pid=%u unit=0x%llX mode:%d->%d",
                                (unsigned)pid, (unsigned long long)(uintptr_t)u,
                                (int)dm_before, (int)dm_after);
                    }
                }
            }
        }
    }

    if (n == 1 || g_last_act_log_tick == 0 || (now - g_last_act_log_tick) >= 2000) {
        g_last_act_log_tick = now;
        uint8_t* mp_ptr = *(uint8_t**)(g_base + RVA_MP_PTR);
        int mp_on = mp_ptr ? 1 : 0;
        int mp_host = (mp_ptr && mp_ptr[0x60] != 0) ? 1 : 0;
        int mp_state = mp_ptr ? (int)mp_ptr[0x308] : -1;
        log_msg("acesApp_actScene tick #%lld dt=%.4f launched=%d mp=%d is_host=%d mp_state=%d mission_time=%.4f",
                (long long)n, dt, launched ? 1 : 0, mp_on, mp_host, mp_state, mt);
    }

    if (launched) {
        int mst = 0, t1 = -1, t2 = -1, tl = -1;
        query_mission_settlement(&mst, &t1, &t2, &tl);
        if ((mst == 2 || mst == 3) && g_settle_tick == 0) {
            g_settle_tick = now;
            g_settle_mt = mt;
            InterlockedExchange(&g_settled_mission_status, mst);
            log_msg("MISSION_SETTLED_DETECTED mt=%.3f role=%d status=%d t1_tickets=%d t2_tickets=%d",
                    (double)mt, (int)g_role, mst, t1, t2);
        }
        if (!g_windowed_mode && g_exit_on_settle_ms >= 0 && g_settle_tick != 0 &&
            (now - g_settle_tick) >= (DWORD)g_exit_on_settle_ms &&
            g_graceful_stop_triggered == 0 &&
            InterlockedCompareExchange(&g_graceful_stop_triggered, 1, 0) == 0) {
            InterlockedExchange(&g_settled_auto_exit, 1);
            log_msg("SETTLED_AUTO_EXIT mt=%.3f status=%d t1_tickets=%d t2_tickets=%d",
                    (double)mt, mst, t1, t2);
            append_metrics_sample(true);
            write_report_json();
            if (g_log_file) fflush(g_log_file);
            if (g_orig_quit_game) {
                g_orig_quit_game(0, NULL);
            }
        }
    }

    if (g_peer_host_lost_stop != 0 && g_graceful_stop_triggered == 0 &&
        InterlockedCompareExchange(&g_graceful_stop_triggered, 1, 0) == 0) {
        log_msg("PEER_HOST_LOST clean shutdown at mt=%.3f: flushing telemetry and calling native quit_game(0, NULL)", (double)mt);
        append_metrics_sample(true);
        write_report_json();
        if (g_log_file) fflush(g_log_file);
        if (g_orig_quit_game) {
            g_orig_quit_game(0, NULL);
        }
    }

    maybe_update_host_control(now, launched);

    static DWORD s_last_stop_poll_tick = 0;
    if (g_graceful_stop_flag_path[0] && g_graceful_stop_triggered == 0 &&
        (s_last_stop_poll_tick == 0 || (now - s_last_stop_poll_tick) >= 250)) {
        s_last_stop_poll_tick = now;
        if (GetFileAttributesA(g_graceful_stop_flag_path) != INVALID_FILE_ATTRIBUTES &&
            InterlockedCompareExchange(&g_graceful_stop_triggered, 1, 0) == 0) {
            log_msg("GRACEFUL_STOP flag detected at mt=%.3f: flushing telemetry and calling native quit_game(0, NULL)", (double)mt);
            append_metrics_sample(true);
            write_report_json();
            if (g_log_file) fflush(g_log_file);
            if (g_orig_quit_game) {
                g_orig_quit_game(0, NULL);
            }
        }
    }

    pace_headless_tick();
}

__attribute__((noinline))
static uint8_t __fastcall detour_is_unit_has_tag(const char* unit_name, const char* tag) {
    uint8_t r = g_orig_is_unit_has_tag(unit_name, tag);
    if (r != 0) return r;
    if (unit_name && unit_name[0] && tag && tag[0]) {
        const char* bare = unit_name;
        bool is_tank = false;
        if (strncmp(unit_name, "tankModels/", 11) == 0) {
            bare = unit_name + 11;
            is_tank = true;
        } else if (g_orig_get_unit_type_by_name &&
                   g_orig_get_unit_type_by_name(bare, "tankModels", 1) == 3) {
            is_tank = true;
        }
        if (is_tank && (strcmp(tag, "tank") == 0 ||
                        strcmp(tag, "type_light_tank") == 0 ||
                        strcmp(tag, "type_medium_tank") == 0 ||
                        strcmp(tag, "type_heavy_tank") == 0 ||
                        strcmp(tag, "type_spaa") == 0 ||
                        strcmp(tag, "type_tank_destroyer") == 0)) {
            LONG cnt = InterlockedIncrement(&g_unit_tag_fallback_logs);
            if (cnt <= 16) {
                log_msg("HOST_UNIT_TAG_FALLBACK #%ld unit='%s' tag='%s' -> 1",
                        (long)cnt, unit_name, tag);
            }
            return 1;
        }
    }
    return 0;
}

__attribute__((noinline))
static uint16_t __fastcall detour_get_unit_type_by_name(const char* name, const char* subdir, uint8_t use_subdir) {
    uint16_t t = g_orig_get_unit_type_by_name(name, subdir, use_subdir);
    if (t == 0xFu && !use_subdir) {
        const char* eff_subdir = (subdir && subdir[0]) ? subdir : "tankModels";
        uint16_t t2 = g_orig_get_unit_type_by_name(name, eff_subdir, 1);
        if (t2 != 0xFu) {
            log_msg("HOST_UNIT_TYPE_FALLBACK name='%s' subdir='%s' type=%u",
                    name ? name : "", eff_subdir, (unsigned)t2);
            return t2;
        }
    }
    return t;
}

__attribute__((noinline))
static void __fastcall detour_quit_game(uint8_t restart, const char* reason) {
    uintptr_t caller = (uintptr_t)__builtin_return_address(0);
    uintptr_t caller_rva = (caller >= g_base) ? (caller - g_base) : 0;
    InterlockedIncrement(&g_quit_game_calls);
    g_last_quit_caller_rva = caller_rva;

    char stack_buf[512] = {0};
    size_t pos = 0;
    uintptr_t sqvm = 0;
    uintptr_t sp_addr = (uintptr_t)__builtin_frame_address(0);
    MEMORY_BASIC_INFORMATION mbi;
    if (VirtualQuery((LPCVOID)sp_addr, &mbi, sizeof(mbi)) && mbi.State == MEM_COMMIT) {
        uintptr_t region_end = (uintptr_t)mbi.BaseAddress + mbi.RegionSize;
        uintptr_t* sp = (uintptr_t*)sp_addr;
        int found = 0;
        for (int i = 0; i < 64; ++i) {
            uintptr_t val_addr = (uintptr_t)(sp + i);
            if (val_addr + sizeof(uintptr_t) > region_end) break;
            uintptr_t v = sp[i];
            if (v == g_base + RVA_QUIT_CALLER_SQ && i + 7 < 64 &&
                (uintptr_t)(sp + i + 7) + sizeof(uintptr_t) <= region_end) {
                uintptr_t cand = sp[i + 7];
                if (cand > 0x10000) sqvm = cand;
            }
            if (found < 16 && v >= g_base + 0x1000 && v < g_base + 0x7000000) {
                int wrote = snprintf(stack_buf + pos, sizeof(stack_buf) - pos,
                                     "%s0x%llX", found ? " " : "", (unsigned long long)(v - g_base));
                if (wrote > 0 && pos + (size_t)wrote < sizeof(stack_buf)) {
                    pos += (size_t)wrote;
                }
                found++;
            }
        }
    }

    log_msg("detour_quit_game: restart=%u reason=0x%llX caller_rva=0x%llX stack_rvas=[%s]",
            (unsigned)restart, (unsigned long long)(uintptr_t)reason,
            (unsigned long long)caller_rva, stack_buf);

    if (sqvm) {
        MEMORY_BASIC_INFORMATION vmbi;
        if (VirtualQuery((LPCVOID)sqvm, &vmbi, sizeof(vmbi)) && vmbi.State == MEM_COMMIT) {
            typedef void (__fastcall *SqFormatStackFn)(void* v, char* buf, int size);
            char sq_buf[2048];
            sq_buf[0] = '\0';
            SqFormatStackFn fmt_sq = (SqFormatStackFn)(g_base + RVA_SQ_FORMAT_STACK);
            fmt_sq((void*)sqvm, sq_buf, (int)sizeof(sq_buf));
            log_msg("detour_quit_game Squirrel callstack:\n%s", sq_buf);
        }
    }

    if (g_graceful_stop_triggered == 0 && is_headless_mission_or_mp() && caller_rva == RVA_QUIT_CALLER_SQ) {
        InterlockedIncrement(&g_quit_suppressed);
        log_msg("SUPPRESSED Squirrel quit_game (caller_rva=0x2A9E3F) to keep headless server alive");
        return;
    }

    if (g_orig_quit_game) {
        g_orig_quit_game(restart, reason);
    }
}

static BOOL WINAPI detour_GetClientRect(HWND hwnd, LPRECT lpRect) {
    if (!lpRect) return FALSE;
    if (hwnd && g_orig_get_client_rect && g_orig_get_client_rect(hwnd, lpRect)) {
        if ((lpRect->right - lpRect->left) != 0 || (lpRect->bottom - lpRect->top) != 0) {
            return TRUE;
        }
    }
    lpRect->left = 0;
    lpRect->top = 0;
    lpRect->right = 1280;
    lpRect->bottom = 720;
    return TRUE;
}

static HWND WINAPI detour_CreateWindowExA(DWORD exStyle, LPCSTR cls, LPCSTR title, DWORD style,
                                          int x, int y, int w, int h, HWND parent, HMENU menu,
                                          HINSTANCE inst, LPVOID param) {
    InterlockedIncrement(&g_cwnd_blocked);
    log_msg("BLOCKED CreateWindowExA cls='%s' title='%s' (%dx%d)",
            cls ? cls : "(null)", title ? title : "(null)", w, h);
    SetLastError(ERROR_SUCCESS);
    return NULL;
}

static HWND WINAPI detour_CreateWindowExW(DWORD exStyle, LPCWSTR cls, LPCWSTR title, DWORD style,
                                          int x, int y, int w, int h, HWND parent, HMENU menu,
                                          HINSTANCE inst, LPVOID param) {
    InterlockedIncrement(&g_cwnd_blocked);
    log_msg("BLOCKED CreateWindowExW (%dx%d)", w, h);
    SetLastError(ERROR_SUCCESS);
    return NULL;
}

static int WINAPI detour_MessageBoxA(HWND hwnd, LPCSTR text, LPCSTR caption, UINT type) {
    InterlockedIncrement(&g_msgbox_blocked);
    log_msg("BLOCKED MessageBoxA caption='%s' text='%s' type=0x%X",
            caption ? caption : "(null)", text ? text : "(null)", type);
    return IDOK;
}

static int WINAPI detour_MessageBoxW(HWND hwnd, LPCWSTR text, LPCWSTR caption, UINT type) {
    InterlockedIncrement(&g_msgbox_blocked);
    char cap_u8[256] = {0}, txt_u8[1024] = {0};
    if (caption) WideCharToMultiByte(CP_UTF8, 0, caption, -1, cap_u8, sizeof(cap_u8) - 1, NULL, NULL);
    if (text)    WideCharToMultiByte(CP_UTF8, 0, text, -1, txt_u8, sizeof(txt_u8) - 1, NULL, NULL);
    log_msg("BLOCKED MessageBoxW caption='%s' text='%s' type=0x%X", cap_u8, txt_u8, type);
    return IDOK;
}

static bool contains_ci(const char* haystack, const char* needle) {
    if (!haystack || !needle || !*needle) return false;
    size_t nlen = strlen(needle);
    for (const char* p = haystack; *p; ++p) {
        if (_strnicmp(p, needle, nlen) == 0) return true;
    }
    return false;
}

static const char* get_basename_u8(const char* path) {
    if (!path) return NULL;
    const char* s1 = strrchr(path, '\\');
    const char* s2 = strrchr(path, '/');
    const char* base = s1 > s2 ? s1 : s2;
    base = base ? (base + 1) : path;
    if (!base[0] || strcmp(base, ".") == 0 || strcmp(base, "..") == 0) return NULL;
    return base;
}

static bool ends_with_ci(const char* str, const char* suffix) {
    if (!str || !suffix) return false;
    size_t slen = strlen(str), flen = strlen(suffix);
    if (slen < flen) return false;
    return _stricmp(str + slen - flen, suffix) == 0;
}

static bool paths_equal_norm_ci(const char* a, const char* b) {
    if (!a || !b) return false;
    while (*a && *b) {
        char ca = (*a == '/') ? '\\' : *a;
        char cb = (*b == '/') ? '\\' : *b;
        if (tolower((unsigned char)ca) != tolower((unsigned char)cb)) return false;
        ++a;
        ++b;
    }
    return *a == '\0' && *b == '\0';
}

static bool should_redirect_lobby_host(const char* host) {
    if (!host || !host[0]) return false;
    if (_stricmp(host, "127.0.0.1") == 0 || _stricmp(host, "localhost") == 0 ||
        _stricmp(host, g_lobby_server_ip) == 0) {
        return false;
    }
    if (_stricmp(host, "login.gaijin.net") == 0 ||
        _stricmp(host, "auth.gaijinent.com") == 0 ||
        _stricmp(host, "auth-fallback.gaijinent.com") == 0 ||
        _stricmp(host, "api.gaijinent.com") == 0) {
        return true;
    }
    if (contains_ci(host, "char-lw-nl-") ||
        contains_ci(host, "inventory-proxy-") ||
        contains_ci(host, "mgate-live-") ||
        contains_ci(host, "mgate-fallback-")) {
        return true;
    }
    if (ends_with_ci(host, ".warthunder.com") ||
        ends_with_ci(host, ".gaijinent.com") ||
        ends_with_ci(host, ".gaijin.net")) {
        return true;
    }
    return false;
}

static int WSAAPI detour_getaddrinfo(PCSTR pNodeName, PCSTR pServiceName, const ADDRINFOA* pHints, PADDRINFOA* ppResult) {
    PCSTR actual_node = pNodeName;
    if (g_role == ROLE_LOBBY && pNodeName && should_redirect_lobby_host(pNodeName)) {
        actual_node = g_lobby_server_ip;
        LONG rc = InterlockedIncrement(&g_dns_redirects);
        if (rc <= 40) {
            log_msg("DNS redirect #%ld: '%s:%s' -> '%s'",
                    (long)rc, pNodeName, pServiceName ? pServiceName : "", g_lobby_server_ip);
        }
    }
    return g_orig_getaddrinfo ? g_orig_getaddrinfo(actual_node, pServiceName, pHints, ppResult) : EAI_FAIL;
}

static int WSAAPI detour_connect(SOCKET s, const struct sockaddr* name, int namelen) {
    if (g_role == ROLE_LOBBY && name && namelen >= (int)sizeof(struct sockaddr_in) && name->sa_family == AF_INET) {
        struct sockaddr_in dst = *(const struct sockaddr_in*)name;
        uint16_t port = ntohs(dst.sin_port);
        if (port == 7853 || port == 8443) {
            unsigned long target_ip = inet_addr(g_lobby_server_ip);
            if (target_ip != INADDR_NONE && dst.sin_addr.s_addr != target_ip) {
                dst.sin_addr.s_addr = target_ip;
                LONG rc = InterlockedIncrement(&g_tcp_connect_redirects);
                if (rc <= 40) {
                    log_msg("TCP connect redirect #%ld: port=%u -> '%s:%u'",
                            (long)rc, (unsigned)port, g_lobby_server_ip, (unsigned)port);
                }
            }
            return g_orig_connect ? g_orig_connect(s, (const struct sockaddr*)&dst, namelen) : SOCKET_ERROR;
        }
    }
    return g_orig_connect ? g_orig_connect(s, name, namelen) : SOCKET_ERROR;
}

static struct hostent* WSAAPI detour_gethostbyname(const char* name) {
    const char* actual_name = name;
    if (g_role == ROLE_LOBBY && name && should_redirect_lobby_host(name)) {
        actual_name = g_lobby_server_ip;
        LONG rc = InterlockedIncrement(&g_dns_redirects);
        if (rc <= 40) {
            log_msg("DNS(gethostbyname) redirect #%ld: '%s' -> '%s'",
                    (long)rc, name, g_lobby_server_ip);
        }
    }
    return g_orig_gethostbyname ? g_orig_gethostbyname(actual_name) : NULL;
}

static bool rewrite_rename_url_a(const char* url, char* out, size_t out_cap) {
    if (!url || !url[0]) return false;
    if (!contains_ci(url, "loginByShortToken") && !contains_ci(url, "store.gaijin.net/user.php")) {
        return false;
    }
    const char* tok = NULL;
    const char* p = url;
    while (*p) {
        if (_strnicmp(p, "short_token=", 12) == 0) {
            tok = p + 12;
            break;
        }
        ++p;
    }
    char tok_buf[128] = {0};
    if (tok) {
        size_t i = 0;
        while (tok[i] && tok[i] != '&' && tok[i] != '#' && i + 1 < sizeof(tok_buf)) {
            tok_buf[i] = tok[i];
            ++i;
        }
        tok_buf[i] = '\0';
    }
    if (tok_buf[0]) {
        snprintf(out, out_cap, "http://%s:%u/account/rename?short_token=%s",
                 g_lobby_server_ip, (unsigned)g_pubcfg_port, tok_buf);
    } else {
        snprintf(out, out_cap, "http://%s:%u/account/rename",
                 g_lobby_server_ip, (unsigned)g_pubcfg_port);
    }
    return true;
}

static HINSTANCE WINAPI detour_ShellExecuteA(HWND hwnd, LPCSTR lpOp, LPCSTR lpFile, LPCSTR lpParams, LPCSTR lpDir, INT nShow) {
    char redir[512];
    if (g_role == ROLE_LOBBY && lpFile && rewrite_rename_url_a(lpFile, redir, sizeof(redir))) {
        log_msg("ShellExecuteA redirect -> '%s'", redir);
        return g_orig_shell_exec_a ? g_orig_shell_exec_a(hwnd, lpOp, redir, lpParams, lpDir, nShow) : (HINSTANCE)32;
    }
    return g_orig_shell_exec_a ? g_orig_shell_exec_a(hwnd, lpOp, lpFile, lpParams, lpDir, nShow) : (HINSTANCE)32;
}

static HINSTANCE WINAPI detour_ShellExecuteW(HWND hwnd, LPCWSTR lpOp, LPCWSTR lpFile, LPCWSTR lpParams, LPCWSTR lpDir, INT nShow) {
    if (g_role == ROLE_LOBBY && lpFile) {
        char url_a[1024];
        int n = WideCharToMultiByte(CP_UTF8, 0, lpFile, -1, url_a, (int)sizeof(url_a), NULL, NULL);
        char redir_a[512];
        if (n > 0 && rewrite_rename_url_a(url_a, redir_a, sizeof(redir_a))) {
            wchar_t redir_w[512];
            MultiByteToWideChar(CP_UTF8, 0, redir_a, -1, redir_w, (int)(sizeof(redir_w) / sizeof(redir_w[0])));
            log_msg("ShellExecuteW redirect -> '%s'", redir_a);
            return g_orig_shell_exec_w ? g_orig_shell_exec_w(hwnd, lpOp, redir_w, lpParams, lpDir, nShow) : (HINSTANCE)32;
        }
    }
    return g_orig_shell_exec_w ? g_orig_shell_exec_w(hwnd, lpOp, lpFile, lpParams, lpDir, nShow) : (HINSTANCE)32;
}

static bool patch_lobby_rsa_keys() {
    if (!g_rsa_der_path[0] || !g_rsa_pem_path[0]) {
        log_msg("FATAL: lobby mode requires WT_ACES_RSA_DER_PATH and WT_ACES_RSA_PEM_PATH");
        return false;
    }
    // 1. Patch DER RSA-2048 SPKI (exact 294 bytes)
    {
        FILE* f = fopen(g_rsa_der_path, "rb");
        if (!f) {
            log_msg("FATAL: failed to open RSA DER '%s'", g_rsa_der_path);
            return false;
        }
        uint8_t der_buf[512];
        size_t der_len = fread(der_buf, 1, sizeof(der_buf), f);
        fclose(f);
        if (der_len != 294) {
            log_msg("FATAL: RSA DER length=%zu expected=294", der_len);
            return false;
        }
        static const uint8_t expected_hdr[8] = {0x30, 0x82, 0x01, 0x22, 0x30, 0x0D, 0x06, 0x09};
        uint8_t* dst = (uint8_t*)(g_base + RVA_RSA_PUBKEY_DER);
        if (memcmp(dst, expected_hdr, sizeof(expected_hdr)) != 0) {
            log_msg("FATAL: RSA DER prefix mismatch at RVA 0x%llX", (unsigned long long)RVA_RSA_PUBKEY_DER);
            return false;
        }
        DWORD oldp = 0;
        if (!VirtualProtect(dst, 294, PAGE_READWRITE, &oldp)) {
            log_msg("FATAL: VirtualProtect failed for RSA DER");
            return false;
        }
        memcpy(dst, der_buf, 294);
        DWORD dummy = 0;
        VirtualProtect(dst, 294, oldp, &dummy);
        InterlockedExchange(&g_rsa_der_patched, 1);
        log_msg("Patched in-memory RSA-2048 DER key at RVA 0x%llX (294 bytes)", (unsigned long long)RVA_RSA_PUBKEY_DER);
    }

    // 2. Patch PEM RSA-2048 SPKI (450 bytes body; preserve trailing '\n' or '\0')
    {
        FILE* f = fopen(g_rsa_pem_path, "rb");
        if (!f) {
            log_msg("FATAL: failed to open RSA PEM '%s'", g_rsa_pem_path);
            return false;
        }
        char raw[1024];
        size_t raw_len = fread(raw, 1, sizeof(raw), f);
        fclose(f);
        char norm[1024];
        size_t norm_len = 0;
        for (size_t i = 0; i < raw_len && norm_len + 2 < sizeof(norm); ++i) {
            if (raw[i] == '\r') continue;
            norm[norm_len++] = raw[i];
        }
        if (norm_len > 0 && norm[norm_len - 1] != '\n') {
            norm[norm_len++] = '\n';
        }
        if (norm_len != 451) {
            log_msg("FATAL: RSA PEM normalized length=%zu expected=451", norm_len);
            return false;
        }
        uint8_t* dst = (uint8_t*)(g_base + RVA_RSA_PUBKEY_PEM);
        static const char expected_pem[] = "-----BEGIN PUBLIC KEY-----";
        if (memcmp(dst, expected_pem, strlen(expected_pem)) != 0) {
            log_msg("FATAL: RSA PEM prefix mismatch at RVA 0x%llX", (unsigned long long)RVA_RSA_PUBKEY_PEM);
            return false;
        }
        size_t patch_len = (dst[450] == '\n') ? 451u : 450u;
        DWORD oldp = 0;
        if (!VirtualProtect(dst, patch_len, PAGE_READWRITE, &oldp)) {
            log_msg("FATAL: VirtualProtect failed for RSA PEM");
            return false;
        }
        memcpy(dst, norm, patch_len);
        DWORD dummy = 0;
        VirtualProtect(dst, patch_len, oldp, &dummy);
        InterlockedExchange(&g_rsa_pem_patched, 1);
        log_msg("Patched in-memory RSA-2048 PEM key at RVA 0x%llX (%zu bytes)",
                (unsigned long long)RVA_RSA_PUBKEY_PEM, patch_len);
    }
    return true;
}

static bool try_redirect_path_u8(const char* path_u8, DWORD desired_access, char* out_u8, size_t cap) {
    if (!path_u8 || !path_u8[0]) return false;
    const char* base = get_basename_u8(path_u8);
    if (!base) return false;
    if (g_role == ROLE_LOBBY) {
        if (g_vanilla_dir[0] && (desired_access & GENERIC_WRITE) == 0 &&
            (_stricmp(base, "gui.vromfs.bin") == 0 ||
             _stricmp(base, "game.vromfs.bin") == 0 ||
             _stricmp(base, "char.vromfs.bin") == 0 ||
             _stricmp(base, "aces.vromfs.bin") == 0)) {
            snprintf(out_u8, cap, "%s\\%s", g_vanilla_dir, base);
            for (char* p = out_u8; *p; ++p) if (*p == '/') *p = '\\';
            if (!paths_equal_norm_ci(path_u8, out_u8)) {
                InterlockedIncrement(&g_lobby_vrom_redirects);
                return true;
            }
            return false;
        }
        if (g_ca_bundle_path[0] && _stricmp(base, "ca-bundle.crt") == 0) {
            snprintf(out_u8, cap, "%s", g_ca_bundle_path);
            for (char* p = out_u8; *p; ++p) if (*p == '/') *p = '\\';
            if (!paths_equal_norm_ci(path_u8, out_u8)) {
                InterlockedIncrement(&g_ca_bundle_redirects);
                return true;
            }
            return false;
        }
        if (_stricmp(base, "config.blk") == 0 && g_runtime_dir[0]) {
            snprintf(out_u8, cap, "%s\\config.blk", g_runtime_dir);
            for (char* p = out_u8; *p; ++p) if (*p == '/') *p = '\\';
            if (!paths_equal_norm_ci(path_u8, out_u8)) {
                InterlockedIncrement(&g_config_blk_redirects);
                return true;
            }
            return false;
        }
    }
    if ((desired_access & GENERIC_WRITE) == 0 && g_mission_override_path[0]) {
        bool is_portable_prefix = contains_ci(path_u8, "wt_aces_missions/") || contains_ci(path_u8, "wt_aces_missions\\");
        bool is_matching_blk = g_mission_override_base[0] && ends_with_ci(base, ".blk") &&
                               _stricmp(base, g_mission_override_base) == 0 &&
                               !paths_equal_norm_ci(path_u8, g_mission_override_path);
        if (is_portable_prefix || is_matching_blk) {
            snprintf(out_u8, cap, "%s", g_mission_override_path);
            for (char* p = out_u8; *p; ++p) if (*p == '/') *p = '\\';
            if (!g_mission_path_requested[0]) {
                strncpy(g_mission_path_requested, path_u8, sizeof(g_mission_path_requested) - 1);
                g_mission_path_requested[sizeof(g_mission_path_requested) - 1] = '\0';
            }
            if (!g_mission_path_resolved[0]) {
                strncpy(g_mission_path_resolved, out_u8, sizeof(g_mission_path_resolved) - 1);
                g_mission_path_resolved[sizeof(g_mission_path_resolved) - 1] = '\0';
            }
            LONG rc = InterlockedIncrement(&g_mission_path_redirects);
            if (rc <= 8) {
                log_msg("MissionPathRedirect #%ld: '%s' -> '%s'", (long)rc, path_u8, out_u8);
            }
            return true;
        }
    }
    const char* target_dir = NULL;
    if (contains_ci(path_u8, ".game_logs")) {
        target_dir = g_game_logs_dir;
    } else if ((desired_access & GENERIC_WRITE) &&
               (contains_ci(path_u8, "cache/das_ast") || contains_ci(path_u8, "cache\\das_ast") ||
                contains_ci(path_u8, "cache/pubcfg") || contains_ci(path_u8, "cache\\pubcfg"))) {
        target_dir = g_cache_dir;
    } else if ((desired_access & GENERIC_WRITE) && _stricmp(base, "config.blk") == 0) {
        target_dir = g_runtime_dir;
    } else if (g_role != ROLE_LOBBY && _stricmp(base, "local-play.blk") == 0 &&
               (contains_ci(path_u8, "offline/") || contains_ci(path_u8, "offline\\"))) {
        target_dir = g_runtime_dir;
    }
    if (!target_dir || !target_dir[0]) return false;
    snprintf(out_u8, cap, "%s\\%s", target_dir, base);
    for (char* p = out_u8; *p; ++p) if (*p == '/') *p = '\\';
    return true;
}

static HANDLE WINAPI detour_CreateFileA(LPCSTR lpFileName, DWORD dwDesiredAccess, DWORD dwShareMode,
                                        LPSECURITY_ATTRIBUTES lpSec, DWORD dwDisp, DWORD dwFlags, HANDLE hTmpl) {
    char redir_a[MAX_PATH] = {0};
    LPCSTR actual = lpFileName;
    if (try_redirect_path_u8(lpFileName, dwDesiredAccess, redir_a, sizeof(redir_a))) {
        actual = redir_a;
        if (InterlockedIncrement(&g_redir_logs) <= 16) {
            log_msg("Redirected CreateFileA('%s') -> '%s'", lpFileName, redir_a);
        }
    }
    HANDLE h = g_orig_cfA(actual, dwDesiredAccess, dwShareMode, lpSec, dwDisp, dwFlags, hTmpl);
    DWORD err = GetLastError();
    if (lpFileName) {
        bool sh = strstr(lpFileName, "shdump") || strstr(lpFileName, "Shader") ||
                  strstr(lpFileName, "shader") || strstr(lpFileName, "stcode");
        if (sh || (h == INVALID_HANDLE_VALUE && InterlockedIncrement(&g_cf_fail_logs) <= 60)) {
            log_msg("CreateFileA('%s') -> %s (err=%lu)", lpFileName, h == INVALID_HANDLE_VALUE ? "FAIL" : "OK", (unsigned long)err);
        }
    }
    SetLastError(err);
    return h;
}

static HANDLE WINAPI detour_CreateFileW(LPCWSTR lpFileName, DWORD dwDesiredAccess, DWORD dwShareMode,
                                        LPSECURITY_ATTRIBUTES lpSec, DWORD dwDisp, DWORD dwFlags, HANDLE hTmpl) {
    char u8[512] = {0};
    char redir_u8[MAX_PATH] = {0};
    wchar_t redir_w[MAX_PATH] = {0};
    LPCWSTR actual = lpFileName;
    if (lpFileName) {
        WideCharToMultiByte(CP_UTF8, 0, lpFileName, -1, u8, sizeof(u8) - 1, NULL, NULL);
        if (try_redirect_path_u8(u8, dwDesiredAccess, redir_u8, sizeof(redir_u8))) {
            if (MultiByteToWideChar(CP_UTF8, 0, redir_u8, -1, redir_w, MAX_PATH) > 0) {
                actual = redir_w;
                if (InterlockedIncrement(&g_redir_logs) <= 16) {
                    log_msg("Redirected CreateFileW('%s') -> '%s'", u8, redir_u8);
                }
            }
        }
    }
    HANDLE h = g_orig_cfW(actual, dwDesiredAccess, dwShareMode, lpSec, dwDisp, dwFlags, hTmpl);
    DWORD err = GetLastError();
    if (lpFileName) {
        bool sh = strstr(u8, "shdump") || strstr(u8, "Shader") ||
                  strstr(u8, "shader") || strstr(u8, "stcode");
        if (sh || (h == INVALID_HANDLE_VALUE && InterlockedIncrement(&g_cf_fail_logs) <= 60)) {
            log_msg("CreateFileW('%s') -> %s (err=%lu)", u8, h == INVALID_HANDLE_VALUE ? "FAIL" : "OK", (unsigned long)err);
        }
    }
    SetLastError(err);
    return h;
}

static DWORD WINAPI detour_GetFileAttributesW(LPCWSTR lpFileName) {
    char u8[512] = {0};
    char redir_u8[MAX_PATH] = {0};
    wchar_t redir_w[MAX_PATH] = {0};
    LPCWSTR actual = lpFileName;
    if (lpFileName) {
        WideCharToMultiByte(CP_UTF8, 0, lpFileName, -1, u8, sizeof(u8) - 1, NULL, NULL);
        if (try_redirect_path_u8(u8, GENERIC_READ, redir_u8, sizeof(redir_u8))) {
            if (MultiByteToWideChar(CP_UTF8, 0, redir_u8, -1, redir_w, MAX_PATH) > 0) {
                actual = redir_w;
            }
        }
    }
    return g_orig_gfaW ? g_orig_gfaW(actual) : INVALID_FILE_ATTRIBUTES;
}

static BOOL WINAPI detour_GetFileAttributesExW(LPCWSTR lpFileName, GET_FILEEX_INFO_LEVELS fInfoLevelId, LPVOID lpFileInformation) {
    char u8[512] = {0};
    char redir_u8[MAX_PATH] = {0};
    wchar_t redir_w[MAX_PATH] = {0};
    LPCWSTR actual = lpFileName;
    if (lpFileName) {
        WideCharToMultiByte(CP_UTF8, 0, lpFileName, -1, u8, sizeof(u8) - 1, NULL, NULL);
        if (try_redirect_path_u8(u8, GENERIC_READ, redir_u8, sizeof(redir_u8))) {
            if (MultiByteToWideChar(CP_UTF8, 0, redir_u8, -1, redir_w, MAX_PATH) > 0) {
                actual = redir_w;
            }
        }
    }
    return g_orig_gfaExW ? g_orig_gfaExW(actual, fInfoLevelId, lpFileInformation) : FALSE;
}

static bool is_aces_single_instance_mutex(LPCSTR lpName) {
    return lpName && (_stricmp(lpName, "Global\\AcesMutex") == 0 ||
                      _stricmp(lpName, "Local\\AcesMutex") == 0 ||
                      _stricmp(lpName, "AcesMutex") == 0);
}

static HANDLE WINAPI detour_OpenMutexA(DWORD dwDesiredAccess, BOOL bInheritHandle, LPCSTR lpName) {
    if (is_aces_single_instance_mutex(lpName)) {
        log_msg("Bypassed OpenMutexA('%s') for multi-instance co-run", lpName);
        SetLastError(ERROR_FILE_NOT_FOUND);
        return NULL;
    }
    return g_orig_open_mutexA ? g_orig_open_mutexA(dwDesiredAccess, bInheritHandle, lpName) : NULL;
}

static HANDLE WINAPI detour_CreateMutexA(LPSECURITY_ATTRIBUTES lpMutexAttributes, BOOL bInitialOwner, LPCSTR lpName) {
    if (is_aces_single_instance_mutex(lpName)) {
        char scoped[128];
        snprintf(scoped, sizeof(scoped), "%s_%lu", lpName, (unsigned long)GetCurrentProcessId());
        log_msg("Scoped CreateMutexA('%s') -> '%s'", lpName, scoped);
        return g_orig_create_mutexA ? g_orig_create_mutexA(lpMutexAttributes, bInitialOwner, scoped) : NULL;
    }
    return g_orig_create_mutexA ? g_orig_create_mutexA(lpMutexAttributes, bInitialOwner, lpName) : NULL;
}

// ============================================================================
// VEH Crash Diagnostics & Telemetry Report
// ============================================================================

static LONG CALLBACK veh_handler(PEXCEPTION_POINTERS ep) {
    DWORD code = ep->ExceptionRecord->ExceptionCode;
    if (code == EXCEPTION_ACCESS_VIOLATION || code == EXCEPTION_ILLEGAL_INSTRUCTION ||
        code == EXCEPTION_INT_DIVIDE_BY_ZERO || code == EXCEPTION_STACK_OVERFLOW) {
        LONG cnt = InterlockedIncrement(&g_exception_count);
        uintptr_t rip = (uintptr_t)ep->ContextRecord->Rip;
        uintptr_t rva = (rip >= g_base) ? (rip - g_base) : 0;
        g_last_exc_code = code;
        g_last_exc_rva = rva;
        if (cnt <= 5) {
            ULONG_PTR rw = ep->ExceptionRecord->NumberParameters >= 1 ? ep->ExceptionRecord->ExceptionInformation[0] : 0;
            ULONG_PTR addr = ep->ExceptionRecord->NumberParameters >= 2 ? ep->ExceptionRecord->ExceptionInformation[1] : 0;
            LONG cur = g_last_slot_idx;
            log_msg("VEH EXCEPTION #%ld: code=0x%08lX rip=0x%llX (rva=0x%llX) rw=%llu target=0x%llX "
                    "rax=0x%llX rcx=0x%llX rdx=0x%llX r8=0x%llX rsp=0x%llX",
                    cnt, (unsigned long)code, (unsigned long long)rip, (unsigned long long)rva,
                    (unsigned long long)rw, (unsigned long long)addr,
                    (unsigned long long)ep->ContextRecord->Rax,
                    (unsigned long long)ep->ContextRecord->Rcx,
                    (unsigned long long)ep->ContextRecord->Rdx,
                    (unsigned long long)ep->ContextRecord->R8,
                    (unsigned long long)ep->ContextRecord->Rsp);
            log_msg("VEH recent d3di slots: %ld, %ld, %ld, %ld, %ld, %ld, %ld, %ld",
                    g_last_slots[(cur) & 15], g_last_slots[(cur - 1) & 15],
                    g_last_slots[(cur - 2) & 15], g_last_slots[(cur - 3) & 15],
                    g_last_slots[(cur - 4) & 15], g_last_slots[(cur - 5) & 15],
                    g_last_slots[(cur - 6) & 15], g_last_slots[(cur - 7) & 15]);
            uintptr_t rsp = (uintptr_t)ep->ContextRecord->Rsp;
            MEMORY_BASIC_INFORMATION mbi;
            if (VirtualQuery((LPCVOID)rsp, &mbi, sizeof(mbi)) && mbi.State == MEM_COMMIT) {
                uintptr_t* sp = (uintptr_t*)rsp;
                log_msg("VEH stack[0..5]: 0x%llX(rva=0x%llX) 0x%llX 0x%llX 0x%llX 0x%llX 0x%llX",
                        (unsigned long long)sp[0], (unsigned long long)(sp[0] >= g_base ? sp[0] - g_base : 0),
                        (unsigned long long)sp[1], (unsigned long long)sp[2],
                        (unsigned long long)sp[3], (unsigned long long)sp[4], (unsigned long long)sp[5]);
            }
        }
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

struct WinInfo {
    char cls[128];
    char title[128];
    bool visible;
};

struct EnumCtx {
    DWORD pid;
    int total_windows;
    int visible_windows;
    int captured;
    WinInfo items[16];
};

static BOOL CALLBACK enum_win_cb(HWND hwnd, LPARAM lp) {
    EnumCtx* ctx = (EnumCtx*)lp;
    DWORD wpid = 0;
    GetWindowThreadProcessId(hwnd, &wpid);
    if (wpid == ctx->pid) {
        bool vis = IsWindowVisible(hwnd) != FALSE;
        ctx->total_windows++;
        if (vis) ctx->visible_windows++;
        if (ctx->captured < 16) {
            WinInfo* w = &ctx->items[ctx->captured++];
            w->cls[0] = '\0';
            w->title[0] = '\0';
            w->visible = vis;
            GetClassNameA(hwnd, w->cls, sizeof(w->cls) - 1);
            wchar_t wtitle[128] = {0};
            GetWindowTextW(hwnd, wtitle, 127);
            WideCharToMultiByte(CP_UTF8, 0, wtitle, -1, w->title, sizeof(w->title) - 1, NULL, NULL);
            w->title[sizeof(w->title) - 1] = '\0';
        }
    }
    return TRUE;
}

static void write_json_str(FILE* f, const char* s) {
    fputc('"', f);
    for (; s && *s; ++s) {
        unsigned char c = (unsigned char)*s;
        if (c == '"' || c == '\\') { fputc('\\', f); fputc(c, f); }
        else if (c == '\n') fputs("\\n", f);
        else if (c == '\r') fputs("\\r", f);
        else if (c == '\t') fputs("\\t", f);
        else if (c < 0x20) fprintf(f, "\\u%04x", (unsigned)c);
        else fputc(c, f);
    }
    fputc('"', f);
}

static bool is_module_loaded(const char* name) {
    return GetModuleHandleA(name) != NULL;
}

static void query_conn_and_unit_counts(int* out_active_clients, int* out_enet_connected,
                                       int* out_observer_active, int* out_residual_units) {
    int enet_connected = 0;
    uint8_t* mp = *(uint8_t**)(g_base + RVA_MP_PTR);
    if (is_readable_ptr(mp, 0x250)) {
        uint8_t* drv = *(uint8_t**)(mp + 0x248);
        if (is_readable_ptr(drv, 0x68)) {
            uint8_t* host = *(uint8_t**)(drv + 0x60);
            if (is_readable_ptr(host, 0x40)) {
                uint8_t* peers = *(uint8_t**)(host + 0x30);
                uint64_t peer_count = *(uint64_t*)(host + 0x38);
                if (peer_count > 256) peer_count = 256;
                for (uint64_t i = 0; i < peer_count; ++i) {
                    uint8_t* ep = peers + i * 0x240;
                    if (is_readable_ptr(ep, 0x40) && *(uint32_t*)(ep + 0x38) == 5u) {
                        enet_connected++;
                    }
                }
            }
        }
    }

    int observer_active = 0;
    EnterCriticalSection(&g_host_mp_cs);
    for (int i = 0; i < 64; ++i) {
        if (g_conn_active[i]) observer_active++;
    }
    LeaveCriticalSection(&g_host_mp_cs);

    int residual_units = 0;
    uint32_t pcount = *(uint32_t*)(g_base + RVA_PLAYERS_COUNT);
    void** players = *(void***)(g_base + RVA_PLAYERS_ARRAY_PTR);
    if (players && pcount > 1 && pcount <= 256) {
        for (uint32_t pid = 1; pid < pcount && pid < 64; ++pid) {
            uint8_t* pl = (uint8_t*)players[pid];
            if (!is_readable_ptr(pl, 0x860)) continue;
            if (*(int64_t*)(pl + 0xB8) <= 0) continue;
            uint64_t raw_u = *(uint64_t*)(pl + 0x848);
            uint8_t* u = (uint8_t*)(raw_u & ~1ULL);
            if (is_readable_ptr(u, OFF_UNIT_INFO + 0x10) && ((*(uint32_t*)(u + 0x90) & 0x04u) == 0)) {
                residual_units++;
            }
        }
    }

    int active_clients = 0;
    if (g_role == ROLE_HOST) active_clients = enet_connected;
    else if (g_role == ROLE_PEER) active_clients = (enet_connected > 0) ? 1 : 0;

    if (out_active_clients) *out_active_clients = active_clients;
    if (out_enet_connected) *out_enet_connected = enet_connected;
    if (out_observer_active) *out_observer_active = observer_active;
    if (out_residual_units) *out_residual_units = residual_units;
}

static ULONGLONG filetime_to_u64(const FILETIME& ft) {
    ULARGE_INTEGER ui;
    ui.LowPart = ft.dwLowDateTime;
    ui.HighPart = ft.dwHighDateTime;
    return ui.QuadPart;
}

static void append_metrics_sample(bool force) {
    if (!g_metrics_path[0]) return;
    static DWORD s_last_metrics_tick = 0;
    DWORD now = GetTickCount();
    if (!force && s_last_metrics_tick != 0 && (now - s_last_metrics_tick) < g_metrics_interval_ms) {
        return;
    }

    EnterCriticalSection(&g_metrics_cs);
    if (!force && s_last_metrics_tick != 0 && (now - s_last_metrics_tick) < g_metrics_interval_ms) {
        LeaveCriticalSection(&g_metrics_cs);
        return;
    }
    s_last_metrics_tick = now;

    ULONGLONG wall_ms = GetTickCount64();
    LONG64 cur_act_ticks = g_act_scene_ticks;
    double act_scene_hz = 0.0;
    if (g_prev_metrics_wall_ms != 0 && wall_ms > g_prev_metrics_wall_ms && cur_act_ticks >= g_prev_metrics_act_ticks) {
        double d_wall_sec = (double)(wall_ms - g_prev_metrics_wall_ms) / 1000.0;
        if (d_wall_sec > 0.0) {
            act_scene_hz = (double)(cur_act_ticks - g_prev_metrics_act_ticks) / d_wall_sec;
        }
    }
    g_prev_metrics_act_ticks = cur_act_ticks;
    g_prev_metrics_wall_ms = wall_ms;

    FILETIME ft_create, ft_exit, ft_kernel, ft_user;
    double cpu_pct = 0.0;
    double cpu_core_pct = 0.0;
    if (GetProcessTimes(GetCurrentProcess(), &ft_create, &ft_exit, &ft_kernel, &ft_user)) {
        ULONGLONG cpu_100ns = filetime_to_u64(ft_kernel) + filetime_to_u64(ft_user);
        if (g_prev_wall_ms != 0 && wall_ms > g_prev_wall_ms && cpu_100ns >= g_prev_cpu_time_100ns) {
            double d_cpu_ms = (double)(cpu_100ns - g_prev_cpu_time_100ns) / 10000.0;
            double d_wall_ms = (double)(wall_ms - g_prev_wall_ms);
            cpu_core_pct = (d_cpu_ms / d_wall_ms) * 100.0;
            DWORD ncpu = g_num_processors ? g_num_processors : 1;
            cpu_pct = cpu_core_pct / (double)ncpu;
        }
        g_prev_cpu_time_100ns = cpu_100ns;
        g_prev_wall_ms = wall_ms;
    }

    PROCESS_MEMORY_COUNTERS_EX pmc;
    ZeroMemory(&pmc, sizeof(pmc));
    pmc.cb = sizeof(pmc);
    double ws_mb = 0.0, priv_mb = 0.0;
    if (GetProcessMemoryInfo(GetCurrentProcess(), (PROCESS_MEMORY_COUNTERS*)&pmc, sizeof(pmc))) {
        ws_mb = (double)pmc.WorkingSetSize / (1024.0 * 1024.0);
        priv_mb = (double)pmc.PrivateUsage / (1024.0 * 1024.0);
    }

    int active_clients = 0, enet_conn = 0, obs_conn = 0, res_units = 0;
    query_conn_and_unit_counts(&active_clients, &enet_conn, &obs_conn, &res_units);

    uint8_t* mp_ptr = *(uint8_t**)(g_base + RVA_MP_PTR);
    int mp_state = mp_ptr ? (int)mp_ptr[0x308] : -1;
    int m_status = 0, t1_tickets = -1, t2_tickets = -1, tl_sec = -1;
    query_mission_settlement(&m_status, &t1_tickets, &t2_tickets, &tl_sec);
    char wall_utc[32];
    format_wall_utc(wall_utc, sizeof(wall_utc));

    FILE* mf = fopen(g_metrics_path, "ab");
    if (mf) {
        fprintf(mf,
                "{\"wall_utc\":\"%s\",\"uptime_ms\":%lu,\"mission_time\":%.4f,\"act_scene_ticks\":%lld,"
                "\"mp_state\":%d,\"mission_status\":%d,\"team1_tickets\":%d,\"team2_tickets\":%d,"
                "\"cpu_pct\":%.2f,\"cpu_core_pct\":%.2f,"
                "\"working_set_mb\":%.2f,\"private_bytes_mb\":%.2f,"
                "\"active_connected_clients\":%d,\"enet_connected_peers\":%d,"
                "\"observer_active_conns\":%d,\"residual_world_units\":%d,"
                "\"disconnect_event_count\":%ld,\"exception_count\":%ld,"
                "\"act_scene_hz\":%.2f,\"tick_hz_target\":%d}\n",
                wall_utc, (unsigned long)now, (double)g_mission_time_last, (long long)cur_act_ticks,
                mp_state, m_status, t1_tickets, t2_tickets,
                cpu_pct, cpu_core_pct, ws_mb, priv_mb,
                active_clients, enet_conn, obs_conn, res_units,
                g_disconnect_event_count, g_exception_count,
                act_scene_hz, g_tick_hz);
        fclose(mf);
        InterlockedIncrement(&g_metrics_samples_written);
    }
    LeaveCriticalSection(&g_metrics_cs);
}

static void write_report_json() {
    if (!g_report_path[0]) return;
    EnumCtx wctx;
    ZeroMemory(&wctx, sizeof(wctx));
    wctx.pid = GetCurrentProcessId();
    EnumWindows(enum_win_cb, (LPARAM)&wctx);

    char tmp_path[MAX_PATH];
    snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", g_report_path);
    FILE* f = fopen(tmp_path, "wb");
    if (!f) return;

    uint8_t* mp_ptr = *(uint8_t**)(g_base + RVA_MP_PTR);
    bool mp_nonnull = mp_ptr != NULL;
    bool mp_is_host = (mp_ptr != NULL && mp_ptr[0x60] != 0);
    int mp_state = mp_ptr ? (int)mp_ptr[0x308] : -1;
    int active_clients = 0, enet_conn = 0, obs_conn = 0, res_units = 0;
    query_conn_and_unit_counts(&active_clients, &enet_conn, &obs_conn, &res_units);
    int m_status = 0, t1_tickets = -1, t2_tickets = -1, tl_sec = -1;
    query_mission_settlement(&m_status, &t1_tickets, &t2_tickets, &tl_sec);

    fprintf(f, "{\n");
    fprintf(f, "  \"pid\": %lu,\n", (unsigned long)GetCurrentProcessId());
    fprintf(f, "  \"role\": ");
    write_json_str(f, g_role_name);
    fprintf(f, ",\n");
    fprintf(f, "  \"windowed_mode\": %s,\n", g_windowed_mode ? "true" : "false");
    fprintf(f, "  \"uptime_ms\": %lu,\n", (unsigned long)GetTickCount());
    fprintf(f, "  \"loaded_graphics_dlls\": {\n");
    fprintf(f, "    \"d3d11.dll\": %s,\n", is_module_loaded("d3d11.dll") ? "true" : "false");
    fprintf(f, "    \"d3d12.dll\": %s,\n", is_module_loaded("d3d12.dll") ? "true" : "false");
    fprintf(f, "    \"dxgi.dll\": %s,\n", is_module_loaded("dxgi.dll") ? "true" : "false");
    fprintf(f, "    \"vulkan-1.dll\": %s,\n", is_module_loaded("vulkan-1.dll") ? "true" : "false");
    fprintf(f, "    \"opengl32.dll\": %s\n", is_module_loaded("opengl32.dll") ? "true" : "false");
    fprintf(f, "  },\n");
    fprintf(f, "  \"window_count_for_pid\": %d,\n", wctx.total_windows);
    fprintf(f, "  \"visible_window_count_for_pid\": %d,\n", wctx.visible_windows);
    fprintf(f, "  \"windows\": [\n");
    for (int i = 0; i < wctx.captured; ++i) {
        fprintf(f, "    {\"class\": ");
        write_json_str(f, wctx.items[i].cls);
        fprintf(f, ", \"title\": ");
        write_json_str(f, wctx.items[i].title);
        fprintf(f, ", \"visible\": %s}%s\n",
                wctx.items[i].visible ? "true" : "false",
                (i + 1 < wctx.captured) ? "," : "");
    }
    fprintf(f, "  ],\n");
    fprintf(f, "  \"milestones\": {\n");
    fprintf(f, "    \"select_driver_calls\": %lld,\n", (long long)g_select_driver_calls);
    fprintf(f, "    \"init_driver_called\": %s,\n", g_init_driver_called ? "true" : "false");
    fprintf(f, "    \"init_video_called\": %s,\n", g_init_video_called ? "true" : "false");
    fprintf(f, "    \"win_init_blocked\": %ld,\n", g_win_init_blocked);
    fprintf(f, "    \"splash_blocked\": %ld,\n", g_splash_blocked);
    fprintf(f, "    \"cwnd_blocked\": %ld,\n", g_cwnd_blocked);
    fprintf(f, "    \"msgbox_blocked\": %ld,\n", g_msgbox_blocked);
    fprintf(f, "    \"act_scene_ticks\": %lld,\n", (long long)g_act_scene_ticks);
    fprintf(f, "    \"tick_hz_target\": %d,\n", g_tick_hz);
    fprintf(f, "    \"startscreen_suppressed\": %ld,\n", g_startscreen_suppressed);
    fprintf(f, "    \"loading_wait_dismissed\": %ld,\n", g_loading_wait_dismissed);
    fprintf(f, "    \"mission_launch_triggered\": %s,\n", g_mission_launch_triggered ? "true" : "false");
    fprintf(f, "    \"host_params_patched\": %ld,\n", g_host_params_patched);
    fprintf(f, "    \"host_conn_accepted\": %ld,\n", g_host_conn_accepted);
    fprintf(f, "    \"host_join_replies_sent\": %ld,\n", g_host_join_replies_sent);
    fprintf(f, "    \"peer_connect_called\": %ld,\n", g_peer_connect_called);
    fprintf(f, "    \"peer_connect_result\": %ld,\n", g_peer_connect_result);
    fprintf(f, "    \"mp_ptr_nonnull\": %s,\n", mp_nonnull ? "true" : "false");
    fprintf(f, "    \"mp_is_host\": %s,\n", mp_is_host ? "true" : "false");
    fprintf(f, "    \"mp_state\": %d,\n", mp_state);
    fprintf(f, "    \"host_mp_state_promoted\": %ld,\n", g_host_mp_state_promoted);
    fprintf(f, "    \"peer_host_conn_ok\": %ld,\n", g_peer_host_conn_ok);
    fprintf(f, "    \"active_connected_clients\": %d,\n", active_clients);
    fprintf(f, "    \"enet_connected_peers\": %d,\n", enet_conn);
    fprintf(f, "    \"observer_active_conns\": %d,\n", obs_conn);
    fprintf(f, "    \"residual_world_units\": %d,\n", res_units);
    fprintf(f, "    \"disconnect_event_count\": %ld,\n", g_disconnect_event_count);
    fprintf(f, "    \"disconnect_cleanup_ms\": %d,\n", g_disconnect_cleanup_ms);
    fprintf(f, "    \"disconnect_cleanups\": %ld,\n", g_disconnect_cleanups);
    fprintf(f, "    \"reconnect_reuses\": %ld,\n", g_reconnect_reuses);
    fprintf(f, "    \"peer_host_lost_stops\": %ld,\n", g_peer_host_lost_stop);
    fprintf(f, "    \"mission_status\": %d,\n", m_status);
    fprintf(f, "    \"settled_mission_status\": %ld,\n", g_settled_mission_status);
    fprintf(f, "    \"team1_tickets\": %d,\n", t1_tickets);
    fprintf(f, "    \"team2_tickets\": %d,\n", t2_tickets);
    fprintf(f, "    \"time_limit_sec\": %d,\n", tl_sec);
    fprintf(f, "    \"mission_end_finally_calls\": %ld,\n", g_mission_end_finally_calls);
    fprintf(f, "    \"mp_win_or_fail_calls\": %ld,\n", g_mp_win_or_fail_calls);
    fprintf(f, "    \"mp_win_or_fail_is_fail\": %ld,\n", g_mp_win_or_fail_is_fail);
    fprintf(f, "    \"mp_game_over_suppressed\": %ld,\n", g_mp_game_over_suppressed);
    fprintf(f, "    \"mp_result_broadcasts\": %ld,\n", g_mp_result_broadcasts);
    fprintf(f, "    \"mp_result_team1_win\": %ld,\n", g_mp_result_team1_win);
    fprintf(f, "    \"mp_result_team2_win\": %ld,\n", g_mp_result_team2_win);
    fprintf(f, "    \"quit_to_debriefing_suppressed\": %ld,\n", g_quit_to_debriefing_suppressed);
    fprintf(f, "    \"quit_to_debriefing_passed\": %ld,\n", g_quit_to_debriefing_passed);
    fprintf(f, "    \"kicks_issued\": %ld,\n", g_kicks_issued);
    fprintf(f, "    \"settle_mt\": %.3f,\n", (double)g_settle_mt);
    fprintf(f, "    \"settled_auto_exit\": %ld,\n", g_settled_auto_exit);
    fprintf(f, "    \"exit_on_settle_ms\": %d,\n", g_exit_on_settle_ms);
    fprintf(f, "    \"graceful_stop_triggered\": %ld,\n", g_graceful_stop_triggered);
    fprintf(f, "    \"metrics_samples_written\": %ld,\n", g_metrics_samples_written);
    fprintf(f, "    \"mission_path_redirects\": %ld,\n", g_mission_path_redirects);
    fprintf(f, "    \"mission_path_requested\": ");
    write_json_str(f, g_mission_path_requested);
    fprintf(f, ",\n");
    fprintf(f, "    \"mission_path_resolved\": ");
    write_json_str(f, g_mission_path_resolved);
    fprintf(f, ",\n");
    fprintf(f, "    \"drive_ticks_injected\": %lld,\n", (long long)g_drive_ticks_injected);
    fprintf(f, "    \"fire_ticks_injected\": %lld,\n", (long long)g_fire_ticks_injected);
    fprintf(f, "    \"dm_part_changed_events\": %lld,\n", (long long)g_dm_part_changed_events);
    fprintf(f, "    \"gm_on_hit_events\": %lld,\n", (long long)g_gm_on_hit_events);
    fprintf(f, "    \"ground_ctrl_tx\": %lld,\n", (long long)g_ground_ctrl_tx);
    fprintf(f, "    \"ground_mpi_b08b_rx\": %lld,\n", (long long)g_ground_mpi_b08b_rx);
    fprintf(f, "    \"ground_mpi_b08c_rx\": %lld,\n", (long long)g_ground_mpi_b08c_rx);
    fprintf(f, "    \"ground_mpi_b0a3_rx\": %lld,\n", (long long)g_ground_mpi_b0a3_rx);
    fprintf(f, "    \"ground_sync_tx\": %lld,\n", (long long)g_ground_sync_tx);
    fprintf(f, "    \"ground_sync_rx\": %lld,\n", (long long)g_ground_sync_rx);
    fprintf(f, "    \"mission_time_first\": %.6f,\n", (double)g_mission_time_first);
    fprintf(f, "    \"mission_time_last\": %.6f,\n", (double)g_mission_time_last);
    fprintf(f, "    \"mission_time_delta\": %.6f,\n", (double)(g_mission_time_last - g_mission_time_first));
    fprintf(f, "    \"quit_game_calls\": %ld,\n", g_quit_game_calls);
    fprintf(f, "    \"quit_game_suppressed\": %ld,\n", g_quit_suppressed);
    fprintf(f, "    \"dns_redirects\": %ld,\n", g_dns_redirects);
    fprintf(f, "    \"lobby_vrom_redirects\": %ld,\n", g_lobby_vrom_redirects);
    fprintf(f, "    \"ca_bundle_redirects\": %ld,\n", g_ca_bundle_redirects);
    fprintf(f, "    \"config_blk_redirects\": %ld,\n", g_config_blk_redirects);
    fprintf(f, "    \"rsa_der_patched\": %ld,\n", g_rsa_der_patched);
    fprintf(f, "    \"rsa_pem_patched\": %ld,\n", g_rsa_pem_patched);
    fprintf(f, "    \"last_quit_caller_rva\": \"0x%llX\",\n", (unsigned long long)g_last_quit_caller_rva);
    fprintf(f, "    \"exception_count\": %ld,\n", g_exception_count);
    fprintf(f, "    \"last_exception_code\": \"0x%08lX\",\n", (unsigned long)g_last_exc_code);
    fprintf(f, "    \"last_exception_rva\": \"0x%llX\"\n", (unsigned long long)g_last_exc_rva);
    fprintf(f, "  },\n");
    fprintf(f, "  \"d3di_slots_called\": {\n");
    bool first = true;
    for (size_t i = 0; i < D3DI_SLOT_COUNT; ++i) {
        LONG64 c = g_slot_hits[i];
        if (c > 0) {
            if (!first) fprintf(f, ",\n");
            fprintf(f, "    \"%u\": %lld", (unsigned)i, (long long)c);
            first = false;
        }
    }
    fprintf(f, "\n  },\n");
    fprintf(f, "  \"mission_time_samples\": [\n");
    LONG sample_cnt = g_time_sample_count;
    if (sample_cnt > MAX_TIME_SAMPLES) sample_cnt = MAX_TIME_SAMPLES;
    for (LONG i = 0; i < sample_cnt; ++i) {
        fprintf(f, "    {\"uptime_ms\": %lu, \"act_ticks\": %lld, \"mission_time\": %.6f}%s\n",
                (unsigned long)g_time_samples[i].uptime_ms,
                (long long)g_time_samples[i].act_ticks,
                (double)g_time_samples[i].mission_time,
                (i + 1 < sample_cnt) ? "," : "");
    }
    fprintf(f, "  ],\n");
    fprintf(f, "  \"disconnect_events\": [\n");
    DisconnectEvent dsnap[MAX_DISCONNECT_EVENTS];
    LONG dcnt = 0;
    EnterCriticalSection(&g_host_mp_cs);
    dcnt = g_disconnect_event_count;
    if (dcnt > MAX_DISCONNECT_EVENTS) dcnt = MAX_DISCONNECT_EVENTS;
    if (dcnt > 0) memcpy(dsnap, g_disconnect_events, (size_t)dcnt * sizeof(DisconnectEvent));
    LeaveCriticalSection(&g_host_mp_cs);
    for (LONG i = 0; i < dcnt; ++i) {
        fprintf(f, "    {\"wall_utc\": ");
        write_json_str(f, dsnap[i].wall_utc);
        fprintf(f, ", \"uptime_ms\": %lu, \"mission_time\": %.3f, \"conn_id\": %u, \"pid\": %d, \"reason_code\": %u, \"reason_name\": ",
                (unsigned long)dsnap[i].uptime_ms, (double)dsnap[i].mission_time,
                (unsigned)dsnap[i].conn_id, (int)dsnap[i].pid, (unsigned)dsnap[i].reason_code);
        write_json_str(f, dsnap[i].reason_name);
        fprintf(f, "}%s\n", (i + 1 < dcnt) ? "," : "");
    }
    fprintf(f, "  ],\n");
    fprintf(f, "  \"tracked_units\": [\n");
    TrackedUnitSummary snap[MAX_TRACKED_UNITS];
    EnterCriticalSection(&g_track_cs);
    memcpy(snap, g_tracked_units, sizeof(snap));
    LeaveCriticalSection(&g_track_cs);
    int valid_cnt = 0;
    for (int i = 0; i < MAX_TRACKED_UNITS; ++i) if (snap[i].valid) valid_cnt++;
    int written = 0;
    for (int i = 0; i < MAX_TRACKED_UNITS; ++i) {
        if (!snap[i].valid) continue;
        fprintf(f, "    {\"pid\": %u, \"army\": %u, \"uid\": %lld, \"nick\": ", snap[i].pid, (unsigned)snap[i].army, (long long)snap[i].uid);
        write_json_str(f, snap[i].nick);
        fprintf(f, ", \"unit\": ");
        write_json_str(f, snap[i].unit_name);
        fprintf(f, ", \"u_uid\": %u, \"first_mt\": %.3f, \"first_pos\": [%.3f, %.3f, %.3f], "
                   "\"last_mt\": %.3f, \"last_pos\": [%.3f, %.3f, %.3f], "
                   "\"last_fwd\": [%.3f, %.3f, %.3f], \"samples\": %ld, "
                   "\"last_flags\": \"0x%X\", \"is_dead\": %s, "
                   "\"dm_total_parts\": %u, \"dm_damaged_parts\": %u, \"dm_destroyed_parts\": %u, "
                   "\"spawns\": %u, \"deaths\": %u, \"shots_fired\": %u, \"units_used\": [",
                (unsigned)snap[i].u_uid, (double)snap[i].first_mt,
                (double)snap[i].first_pos[0], (double)snap[i].first_pos[1], (double)snap[i].first_pos[2],
                (double)snap[i].last_mt,
                (double)snap[i].last_pos[0], (double)snap[i].last_pos[1], (double)snap[i].last_pos[2],
                (double)snap[i].last_fwd[0], (double)snap[i].last_fwd[1], (double)snap[i].last_fwd[2],
                snap[i].sample_count,
                (unsigned)snap[i].last_flags,
                ((snap[i].last_flags & 0x10u) != 0) ? "true" : "false",
                (unsigned)snap[i].dm_total_parts,
                (unsigned)snap[i].dm_damaged_parts,
                (unsigned)snap[i].dm_destroyed_parts,
                (unsigned)snap[i].spawns,
                (unsigned)snap[i].deaths,
                (unsigned)snap[i].shots_fired);
        for (uint8_t ui = 0; ui < snap[i].units_used_count && ui < 8; ++ui) {
            if (ui > 0) fputc(',', f);
            write_json_str(f, snap[i].units_used[ui]);
        }
        fprintf(f, "], \"dm_damaged_summary\": ");
        write_json_str(f, snap[i].dm_damaged_summary);
        fprintf(f, "}%s\n", (++written < valid_cnt) ? "," : "");
    }
    fprintf(f, "  ]\n");
    fprintf(f, "}\n");
    fclose(f);
    MoveFileExA(tmp_path, g_report_path, MOVEFILE_REPLACE_EXISTING);
}

static DWORD WINAPI report_thread_proc(LPVOID) {
    while (WaitForSingleObject(g_stop_event, 500) == WAIT_TIMEOUT) {
        append_metrics_sample(false);
        write_report_json();
    }
    append_metrics_sample(true);
    write_report_json();
    return 0;
}

static bool install_hooks() {
    static const uint8_t p_sel[8]  = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54};
    static const uint8_t p_drv[8]  = {0x56,0x48,0x83,0xEC,0x30,0x48,0x8D,0x4C};
    static const uint8_t p_vid[8]  = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54};
    static const uint8_t p_win[8]  = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54};
    static const uint8_t p_spl[8]  = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54};
    static const uint8_t p_udir[8] = {0x56,0x57,0x48,0x81,0xEC,0x48,0x02,0x00};
    static const uint8_t p_act[19] = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0xE8,0x00,0x00,0x00};
    static const uint8_t p_quit[19] = {0x56,0x53,0x48,0x83,0xEC,0x48,0x83,0x3D,0xEB,0x2B,0x03,0x07,0x00,0x0F,0x85,0xDA,0x00,0x00,0x00};
    static const uint8_t p_gui_load[18] = {0x41,0x56,0x56,0x57,0x53,0x48,0x81,0xEC,0xB8,0x00,0x00,0x00,0x48,0x89,0xD7,0x48,0x89,0xCE};
    static const uint8_t p_start_logos[16] = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x55,0x53,0x48,0x83,0xEC,0x68};
    static const uint8_t p_sp_dump[16] = {0x56,0x57,0x48,0x81,0xEC,0x88,0x00,0x00,0x00,0x48,0x89,0xCE,0x48,0x8B,0x41,0x38};
    static const uint8_t p_obs_conn[16] = {0x48,0x8B,0x0D,0x79,0x17,0x9E,0x07,0x48,0x85,0xC9,0x74,0x08,0x8B,0x52,0x70,0xE9};
    static const uint8_t p_obs_disc[17] = {0x48,0x8B,0x0D,0x59,0x17,0x9E,0x07,0x48,0x85,0xC9,0x74,0x19,0x48,0x85,0xD2,0x74,0x08};
    static const uint8_t p_obs_pkt[19]  = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0xE8,0x00,0x00,0x00};
    static const uint8_t p_gctrl[19]    = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0x88,0x03,0x00,0x00};
    static const uint8_t p_send_gctrl[15] = {0x41,0x56,0x56,0x57,0x53,0x48,0x81,0xEC,0x18,0x01,0x00,0x00,0x4C,0x89,0xCE};
    static const uint8_t p_disp_mpi[22] = {0x41,0x56,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0x20,0x02,0x00,0x00,0x44,0x0F,0x29,0xBC,0x24,0x10,0x02,0x00,0x00};

    if (g_role == ROLE_LOBBY) {
        if (!check_prologue(RVA_WTX_USER_DIR, p_udir, 8)) return false;
        if (!check_prologue(RVA_ACES_ACT_SCENE, p_act, 19)) return false;
        if (!check_prologue(RVA_QUIT_GAME, p_quit, 19)) return false;
        static const uint8_t p_dsk_upd_l[19] = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0xC8,0x00,0x00,0x00};
        bool hook_dsk = (RVA_DASKIES_SHADER_UPDATE != 0) && check_prologue(RVA_DASKIES_SHADER_UPDATE, p_dsk_upd_l, 19);
        if (!hook_dsk) {
            log_msg("INFO: daskies_shader_update guard disabled/skipped for 2.63.0.47");
        }

        g_trampoline_mem = (uint8_t*)VirtualAlloc(NULL, 2048, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
        if (!g_trampoline_mem) return false;
        memcpy(g_trampoline_mem, (const void*)(g_base + RVA_ACES_ACT_SCENE), 19);
        write_abs_jump(g_trampoline_mem + 19, (const void*)(g_base + RVA_ACES_ACT_SCENE + 19));
        g_orig_act_scene = (ActSceneFn)(void*)g_trampoline_mem;

        uint8_t* qt = g_trampoline_mem + 64;
        static const uint8_t qt_head[6] = {0x56, 0x53, 0x48, 0x83, 0xEC, 0x48};
        memcpy(qt, qt_head, 6);
        qt[6] = 0x48; qt[7] = 0xB8;
        uint64_t flag_addr = (uint64_t)(g_base + RVA_QUIT_ALREADY_FLAG);
        memcpy(qt + 8, &flag_addr, 8);
        qt[16] = 0x83; qt[17] = 0x38; qt[18] = 0x00;
        qt[19] = 0x75; qt[20] = 0x0E;
        write_abs_jump(qt + 21, (const void*)(g_base + RVA_QUIT_GAME + 19));
        write_abs_jump(qt + 35, (const void*)(g_base + RVA_QUIT_GAME_RET));
        g_orig_quit_game = (QuitGameFn)(void*)qt;

        if (hook_dsk) {
            uint8_t* dsk = g_trampoline_mem + 1024;
            dsk[0] = 0x48; dsk[1] = 0xB8;
            uint64_t dsk_ptr_addr = (uint64_t)(g_base + RVA_DASKIES_PTR);
            memcpy(dsk + 2, &dsk_ptr_addr, 8);
            dsk[10] = 0x48; dsk[11] = 0x8B; dsk[12] = 0x00;
            dsk[13] = 0x48; dsk[14] = 0x85; dsk[15] = 0xC0;
            dsk[16] = 0x75; dsk[17] = 0x01;
            dsk[18] = 0xC3;
            memcpy(dsk + 19, (const void*)(g_base + RVA_DASKIES_SHADER_UPDATE), 19);
            write_abs_jump(dsk + 38, (const void*)(g_base + RVA_DASKIES_SHADER_UPDATE + 19));
        }

        patch_iat_entry("USER32.dll", "MessageBoxA", (void*)&detour_MessageBoxA);
        patch_iat_entry("USER32.dll", "MessageBoxW", (void*)&detour_MessageBoxW);
        patch_iat_entry("KERNEL32.dll", "CreateFileA", (void*)&detour_CreateFileA, (void**)&g_orig_cfA);
        patch_iat_entry("KERNEL32.dll", "CreateFileW", (void*)&detour_CreateFileW, (void**)&g_orig_cfW);
        patch_iat_entry("KERNEL32.dll", "GetFileAttributesW", (void*)&detour_GetFileAttributesW, (void**)&g_orig_gfaW);
        patch_iat_entry("KERNEL32.dll", "GetFileAttributesExW", (void*)&detour_GetFileAttributesExW, (void**)&g_orig_gfaExW);
        patch_iat_entry("KERNEL32.dll", "OpenMutexA", (void*)&detour_OpenMutexA, (void**)&g_orig_open_mutexA);
        patch_iat_entry("KERNEL32.dll", "CreateMutexA", (void*)&detour_CreateMutexA, (void**)&g_orig_create_mutexA);
        if (!patch_iat_entry("WS2_32.dll", "getaddrinfo", (void*)&detour_getaddrinfo, (void**)&g_orig_getaddrinfo)) {
            log_msg("FATAL: failed to IAT hook WS2_32.dll!getaddrinfo");
            return false;
        }
        if (!patch_iat_ordinal("WS2_32.dll", 4, "connect", (void*)&detour_connect, (void**)&g_orig_connect)) {
            log_msg("FATAL: failed to IAT hook WS2_32.dll!connect (ord=4)");
            return false;
        }
        if (!patch_iat_ordinal("WS2_32.dll", 52, "gethostbyname", (void*)&detour_gethostbyname, (void**)&g_orig_gethostbyname)) {
            log_msg("WARN: WS2_32.dll!gethostbyname (ord=52) not hooked");
        }
        patch_iat_entry("SHELL32.dll", "ShellExecuteW", (void*)&detour_ShellExecuteW, (void**)&g_orig_shell_exec_w);
        patch_iat_entry("SHELL32.dll", "ShellExecuteA", (void*)&detour_ShellExecuteA, (void**)&g_orig_shell_exec_a);

        if (!write_abs_jump((void*)(g_base + RVA_WTX_USER_DIR), (const void*)&detour_wtx_user_dir)) return false;
        if (!write_abs_jump((void*)(g_base + RVA_ACES_ACT_SCENE), (const void*)&detour_act_scene)) return false;
        if (hook_dsk) {
            if (!write_abs_jump((void*)(g_base + RVA_DASKIES_SHADER_UPDATE), (const void*)(g_trampoline_mem + 1024))) return false;
        }
        if (!patch_lobby_rsa_keys()) return false;
        static const uint8_t p_force_false[5] = {0xC6, 0x44, 0x24, 0x20, 0x00};
        static const uint8_t p_force_true[5]  = {0xC6, 0x44, 0x24, 0x20, 0x01};
        if (check_prologue(RVA_FORCE_DISABLE_NET, p_force_false, 5) &&
            check_prologue(RVA_FORCE_OFFLINE_CFG, p_force_false, 5)) {
            log_msg("Official online binary detected (disableNetwork=false, offlineConfigs=false); skipping WTX offline unpatch");
        } else if (check_prologue(RVA_FORCE_DISABLE_NET, p_force_true, 5) &&
                   check_prologue(RVA_FORCE_OFFLINE_CFG, p_force_true, 5)) {
            DWORD oldp_f = 0, dummy_f = 0;
            uint8_t* dn_byte = (uint8_t*)(g_base + RVA_FORCE_DISABLE_NET + 4);
            uint8_t* oc_byte = (uint8_t*)(g_base + RVA_FORCE_OFFLINE_CFG + 4);
            if (!VirtualProtect(dn_byte, 1, PAGE_EXECUTE_READWRITE, &oldp_f)) return false;
            *dn_byte = 0x00;
            VirtualProtect(dn_byte, 1, oldp_f, &dummy_f);
            FlushInstructionCache(GetCurrentProcess(), dn_byte, 1);
            if (!VirtualProtect(oc_byte, 1, PAGE_EXECUTE_READWRITE, &oldp_f)) return false;
            *oc_byte = 0x00;
            VirtualProtect(oc_byte, 1, oldp_f, &dummy_f);
            FlushInstructionCache(GetCurrentProcess(), oc_byte, 1);
            log_msg("Patched in-memory disableNetwork=false & offlineConfigs=false for lobby mode");
            static const uint8_t p_sq_offline[8] = {0x48, 0xC7, 0x46, 0x08, 0x01, 0x00, 0x00, 0x00};
            if (!check_prologue(RVA_SQ_IS_OFFLINE_BOOL, p_sq_offline, 8)) {
                log_msg("FATAL: sq_is_offline_version pattern mismatch");
                return false;
            }
            uint8_t* sq_off_byte = (uint8_t*)(g_base + RVA_SQ_IS_OFFLINE_BOOL + 4);
            if (!VirtualProtect(sq_off_byte, 1, PAGE_EXECUTE_READWRITE, &oldp_f)) return false;
            *sq_off_byte = 0x00;
            VirtualProtect(sq_off_byte, 1, oldp_f, &dummy_f);
            FlushInstructionCache(GetCurrentProcess(), sq_off_byte, 1);
            log_msg("Patched in-memory sq_is_offline_version=false for lobby mode");
        } else {
            log_msg("FATAL: disableNetwork/offlineConfigs pattern mismatch");
            return false;
        }
        log_msg("Lobby hooks installed cleanly (server_ip=%s vanilla='%s' ca='%s').",
                g_lobby_server_ip, g_vanilla_dir, g_ca_bundle_path);
        return true;
    }

    if (!g_windowed_mode) {
        if (!check_prologue(RVA_SELECT_DRIVER, p_sel, 8)) return false;
        if (!check_prologue(RVA_D3D_INIT_DRIVER, p_drv, 8)) return false;
        if (!check_prologue(RVA_D3D_INIT_VIDEO, p_vid, 8)) return false;
        if (!check_prologue(RVA_WIN32_WINDOW_INIT, p_win, 8)) return false;
        if (!check_prologue(RVA_WIN_SPLASH, p_spl, 8)) return false;
    }
    if (!check_prologue(RVA_WTX_USER_DIR, p_udir, 8)) return false;
    if (!check_prologue(RVA_ACES_ACT_SCENE, p_act, 19)) return false;
    if (!check_prologue(RVA_QUIT_GAME, p_quit, 19)) return false;
    if (!check_prologue(RVA_GUI_LOAD_SCENE, p_gui_load, 18)) return false;
    if (!check_prologue(RVA_DO_ENTER_START_LOGOS, p_start_logos, 16)) return false;
    if (!check_prologue(RVA_SESSION_PARAMS_DUMP, p_sp_dump, 16)) return false;
    if (!check_prologue(RVA_NET_OBSERVER_ON_CONNECT, p_obs_conn, 16)) return false;
    if (!check_prologue(RVA_NET_OBSERVER_ON_DISCONNECT, p_obs_disc, 17)) return false;
    if (!check_prologue(RVA_NET_OBSERVER_ON_PACKET, p_obs_pkt, 19)) return false;
    if (!check_prologue(RVA_GROUND_UPDATE_CONTROLS, p_gctrl, 19)) return false;
    if (!check_prologue(RVA_SEND_GROUND_CONTROLS, p_send_gctrl, 15)) return false;
    if (!check_prologue(RVA_GROUND_DISPATCH_MPI, p_disp_mpi, 22)) return false;
    static const uint8_t p_set_delayed[16] = {0x56,0x48,0x83,0xEC,0x20,0x8B,0x81,0x90,0x00,0x00,0x00,0xA8,0x04,0x0F,0x94,0xC0};
    if (!check_prologue(RVA_UNIT_SET_DELAYED, p_set_delayed, 16)) return false;
    static const uint8_t p_init_role[16] = {0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0xA8,0x00,0x00,0x00,0x0F,0x29,0xB4,0x24,0x90};
    if (!check_prologue(RVA_UNIT_INIT_ROLE, p_init_role, 16)) return false;
    static const uint8_t p_dmg_mode[14] = {0x56,0x57,0x55,0x53,0x48,0x83,0xEC,0x28,0x39,0x91,0x2C,0x22,0x00,0x00};
    if (!check_prologue(RVA_GM_SET_DAMAGE_MODE, p_dmg_mode, 14)) return false;
    static const uint8_t p_send_gsync[19] = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0xC8,0x04,0x00,0x00};
    if (!check_prologue(RVA_SEND_GROUND_MODELS_DATA, p_send_gsync, 19)) return false;
    static const uint8_t p_recv_gsync[19] = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0xD8,0x01,0x00,0x00};
    if (!check_prologue(RVA_RECV_GROUND_MODELS_DATA, p_recv_gsync, 19)) return false;
    static const uint8_t p_dm_chg[15] = {0x41,0x57,0x41,0x56,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0x18,0x01,0x00,0x00};
    if (!check_prologue(RVA_ON_PART_DM_STATE_CHANGED, p_dm_chg, 15)) return false;
    static const uint8_t p_gm_hit[19] = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0xD8,0x00,0x00,0x00};
    if (!check_prologue(RVA_DO_PART_DM_GM_ON_HIT, p_gm_hit, 19)) return false;
    static const uint8_t p_end_fin[18] = {0x56,0x57,0x53,0x48,0x81,0xEC,0x10,0x01,0x00,0x00,0x0F,0x29,0xB4,0x24,0x00,0x01,0x00,0x00};
    if (!check_prologue(RVA_MISSION_END_FINALLY, p_end_fin, 18)) return false;
    static const uint8_t p_win_fail[20] = {0x41,0x57,0x41,0x56,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0xF8,0x00,0x00,0x00,0x89,0xD6,0x48,0x89,0xCF};
    if (!check_prologue(RVA_MP_ON_WIN_OR_FAIL, p_win_fail, 20)) return false;
    static const uint8_t p_mp_go[20] = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x53,0x48,0x83,0xEC,0x40,0x89,0xD6,0x48,0x89,0xCF};
    if (!check_prologue(RVA_MP_GAME_OVER, p_mp_go, 20)) return false;
    static const uint8_t p_dsk_upd[19] = {0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x56,0x57,0x55,0x53,0x48,0x81,0xEC,0xC8,0x00,0x00,0x00};
    bool hook_dsk = (RVA_DASKIES_SHADER_UPDATE != 0) && check_prologue(RVA_DASKIES_SHADER_UPDATE, p_dsk_upd, 19);
    if (g_windowed_mode) {
        static const uint8_t p_lm_biome[14] = {0x41,0x57,0x41,0x56,0x56,0x57,0x53,0x48,0x81,0xEC,0x90,0x00,0x00,0x00};
        if (!check_prologue(RVA_LANDMESH_SET_BIOME_VARS, p_lm_biome, 14)) return false;
        static const uint8_t p_wr_ren[20] = {0x56,0x57,0x53,0x48,0x81,0xEC,0xC0,0x00,0x00,0x00,0x48,0x89,0xCE,0x48,0x8B,0x05,0x64,0xF6,0x45,0x06};
        if (!check_prologue(RVA_WORLD_RENDERER_RENDER, p_wr_ren, 20)) return false;
    }

    g_trampoline_mem = (uint8_t*)VirtualAlloc(NULL, 2048, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!g_trampoline_mem) return false;
    memcpy(g_trampoline_mem, (const void*)(g_base + RVA_ACES_ACT_SCENE), 19);
    write_abs_jump(g_trampoline_mem + 19, (const void*)(g_base + RVA_ACES_ACT_SCENE + 19));
    g_orig_act_scene = (ActSceneFn)(void*)g_trampoline_mem;

    uint8_t* qt = g_trampoline_mem + 64;
    static const uint8_t qt_head[6] = {0x56, 0x53, 0x48, 0x83, 0xEC, 0x48}; // push rsi; push rbx; sub rsp, 0x48
    memcpy(qt, qt_head, 6);
    qt[6] = 0x48; qt[7] = 0xB8; // movabs rax, g_base + RVA_QUIT_ALREADY_FLAG
    uint64_t flag_addr = (uint64_t)(g_base + RVA_QUIT_ALREADY_FLAG);
    memcpy(qt + 8, &flag_addr, 8);
    qt[16] = 0x83; qt[17] = 0x38; qt[18] = 0x00; // cmp dword ptr [rax], 0
    qt[19] = 0x75; qt[20] = 0x0E; // jne +14 (skip 14-byte jump to 0xEF81B3)
    write_abs_jump(qt + 21, (const void*)(g_base + RVA_QUIT_GAME + 19));
    write_abs_jump(qt + 35, (const void*)(g_base + RVA_QUIT_GAME_RET));
    g_orig_quit_game = (QuitGameFn)(void*)qt;

    uint8_t* glt = g_trampoline_mem + 128;
    memcpy(glt, (const void*)(g_base + RVA_GUI_LOAD_SCENE), 18);
    write_abs_jump(glt + 18, (const void*)(g_base + RVA_GUI_LOAD_SCENE + 18));
    g_orig_gui_load_scene = (GuiLoadSceneFn)(void*)glt;

    uint8_t* slt = g_trampoline_mem + 192;
    memcpy(slt, (const void*)(g_base + RVA_DO_ENTER_START_LOGOS), 16);
    write_abs_jump(slt + 16, (const void*)(g_base + RVA_DO_ENTER_START_LOGOS + 16));
    g_orig_do_enter_start_logos = (DoEnterStartLogosFn)(void*)slt;

    uint8_t* sdt = g_trampoline_mem + 256;
    memcpy(sdt, (const void*)(g_base + RVA_SESSION_PARAMS_DUMP), 16);
    write_abs_jump(sdt + 16, (const void*)(g_base + RVA_SESSION_PARAMS_DUMP + 16));
    g_orig_session_params_dump = (SessionParamsDumpFn)(void*)sdt;

    uint8_t* opt = g_trampoline_mem + 320;
    memcpy(opt, (const void*)(g_base + RVA_NET_OBSERVER_ON_PACKET), 19);
    write_abs_jump(opt + 19, (const void*)(g_base + RVA_NET_OBSERVER_ON_PACKET + 19));
    g_orig_net_observer_on_packet = (NetObserverOnPacketFn)(void*)opt;

    uint8_t* gct = g_trampoline_mem + 384;
    memcpy(gct, (const void*)(g_base + RVA_GROUND_UPDATE_CONTROLS), 19);
    write_abs_jump(gct + 19, (const void*)(g_base + RVA_GROUND_UPDATE_CONTROLS + 19));
    g_orig_ground_update_controls = (GroundUpdateControlsFn)(void*)gct;

    uint8_t* sgc = g_trampoline_mem + 448;
    memcpy(sgc, (const void*)(g_base + RVA_SEND_GROUND_CONTROLS), 15);
    write_abs_jump(sgc + 15, (const void*)(g_base + RVA_SEND_GROUND_CONTROLS + 15));
    g_orig_send_ground_controls = (SendGroundControlsFn)(void*)sgc;

    uint8_t* gdm = g_trampoline_mem + 512;
    memcpy(gdm, (const void*)(g_base + RVA_GROUND_DISPATCH_MPI), 22);
    write_abs_jump(gdm + 22, (const void*)(g_base + RVA_GROUND_DISPATCH_MPI + 22));
    g_orig_ground_dispatch_mpi = (GroundDispatchMpiFn)(void*)gdm;

    uint8_t* sgs = g_trampoline_mem + 576;
    memcpy(sgs, (const void*)(g_base + RVA_SEND_GROUND_MODELS_DATA), 19);
    write_abs_jump(sgs + 19, (const void*)(g_base + RVA_SEND_GROUND_MODELS_DATA + 19));
    g_orig_send_ground_models_data = (SendGroundModelsDataFn)(void*)sgs;

    uint8_t* rgs = g_trampoline_mem + 640;
    memcpy(rgs, (const void*)(g_base + RVA_RECV_GROUND_MODELS_DATA), 19);
    write_abs_jump(rgs + 19, (const void*)(g_base + RVA_RECV_GROUND_MODELS_DATA + 19));
    g_orig_recv_ground_models_data = (RecvGroundModelsDataFn)(void*)rgs;

    if (g_windowed_mode) {
        uint8_t* lmb = g_trampoline_mem + 704;
        memcpy(lmb, (const void*)(g_base + RVA_LANDMESH_SET_BIOME_VARS), 14);
        write_abs_jump(lmb + 14, (const void*)(g_base + RVA_LANDMESH_SET_BIOME_VARS + 14));
        g_orig_landmesh_set_biome_vars = (LandMeshSetBiomeVarsFn)(void*)lmb;

        uint8_t* wr = g_trampoline_mem + 768;
        memcpy(wr, (const void*)(g_base + RVA_WORLD_RENDERER_RENDER), 13);
        wr[13] = 0x48; wr[14] = 0xB8; // movabs rax, g_base + RVA_ACES_APP_PTR
        uint64_t app_ptr_addr = (uint64_t)(g_base + RVA_ACES_APP_PTR);
        memcpy(wr + 15, &app_ptr_addr, 8);
        wr[23] = 0x48; wr[24] = 0x8B; wr[25] = 0x00; // mov rax, [rax]
        write_abs_jump(wr + 26, (const void*)(g_base + RVA_WORLD_RENDERER_RENDER + 20));
        g_orig_world_renderer_render = (WorldRendererRenderFn)(void*)wr;
    }

    // Guard daskies shader update when matched for current game version.
    if (hook_dsk) {
        uint8_t* dsk = g_trampoline_mem + 1024;
        dsk[0] = 0x48; dsk[1] = 0xB8; // movabs rax, g_base + RVA_DASKIES_PTR
        uint64_t dsk_ptr_addr = (uint64_t)(g_base + RVA_DASKIES_PTR);
        memcpy(dsk + 2, &dsk_ptr_addr, 8);
        dsk[10] = 0x48; dsk[11] = 0x8B; dsk[12] = 0x00; // mov rax, [rax]
        dsk[13] = 0x48; dsk[14] = 0x85; dsk[15] = 0xC0; // test rax, rax
        dsk[16] = 0x75; dsk[17] = 0x01;                   // jne +1
        dsk[18] = 0xC3;                                   // ret
        memcpy(dsk + 19, (const void*)(g_base + RVA_DASKIES_SHADER_UPDATE), 19);
        write_abs_jump(dsk + 38, (const void*)(g_base + RVA_DASKIES_SHADER_UPDATE + 19));
    }

    uint8_t* dm_chg_t = g_trampoline_mem + 832;
    memcpy(dm_chg_t, (const void*)(g_base + RVA_ON_PART_DM_STATE_CHANGED), 15);
    write_abs_jump(dm_chg_t + 15, (const void*)(g_base + RVA_ON_PART_DM_STATE_CHANGED + 15));
    g_orig_on_part_dm_state_changed = (OnPartDmStateChangedFn)(void*)dm_chg_t;

    uint8_t* gm_hit_t = g_trampoline_mem + 896;
    memcpy(gm_hit_t, (const void*)(g_base + RVA_DO_PART_DM_GM_ON_HIT), 19);
    write_abs_jump(gm_hit_t + 19, (const void*)(g_base + RVA_DO_PART_DM_GM_ON_HIT + 19));
    g_orig_do_part_dm_gm_on_hit = (DoPartDmGmOnHitFn)(void*)gm_hit_t;

    uint8_t* end_fin_t = g_trampoline_mem + 1088;
    memcpy(end_fin_t, (const void*)(g_base + RVA_MISSION_END_FINALLY), 18);
    write_abs_jump(end_fin_t + 18, (const void*)(g_base + RVA_MISSION_END_FINALLY + 18));
    g_orig_mission_end_finally = (MissionEndFinallyFn)(void*)end_fin_t;

    uint8_t* win_fail_t = g_trampoline_mem + 1152;
    memcpy(win_fail_t, (const void*)(g_base + RVA_MP_ON_WIN_OR_FAIL), 20);
    write_abs_jump(win_fail_t + 20, (const void*)(g_base + RVA_MP_ON_WIN_OR_FAIL + 20));
    g_orig_mp_on_win_or_fail = (MpOnWinOrFailFn)(void*)win_fail_t;

    uint8_t* mp_go_t = g_trampoline_mem + 1216;
    memcpy(mp_go_t, (const void*)(g_base + RVA_MP_GAME_OVER), 20);
    write_abs_jump(mp_go_t + 20, (const void*)(g_base + RVA_MP_GAME_OVER + 20));
    g_orig_mp_game_over = (MpGameOverFn)(void*)mp_go_t;

    uint8_t* sqtd_t = g_trampoline_mem + 1280;
    memcpy(sqtd_t, (const void*)(g_base + RVA_ACES_SET_QUIT_TO_DEBRIEFING), 16);
    write_abs_jump(sqtd_t + 16, (const void*)(g_base + RVA_ACES_SET_QUIT_TO_DEBRIEFING + 16));
    g_orig_set_quit_to_debriefing = (SetQuitToDebriefingFn)(void*)sqtd_t;

    DWORD oldp = 0;
    if (!g_windowed_mode) {
        void** iat_a = (void**)(g_base + RVA_IAT_CREATE_WND_A);
        if (VirtualProtect(iat_a, sizeof(void*), PAGE_READWRITE, &oldp)) {
            g_orig_cwndA = (CreateWindowExAFn)*iat_a;
            *iat_a = (void*)&detour_CreateWindowExA;
            VirtualProtect(iat_a, sizeof(void*), oldp, &oldp);
        }
        void** iat_w = (void**)(g_base + RVA_IAT_CREATE_WND_W);
        if (VirtualProtect(iat_w, sizeof(void*), PAGE_READWRITE, &oldp)) {
            g_orig_cwndW = (CreateWindowExWFn)*iat_w;
            *iat_w = (void*)&detour_CreateWindowExW;
            VirtualProtect(iat_w, sizeof(void*), oldp, &oldp);
        }
    }
    patch_iat_entry("USER32.dll", "MessageBoxA", (void*)&detour_MessageBoxA);
    patch_iat_entry("USER32.dll", "MessageBoxW", (void*)&detour_MessageBoxW);
    if (!g_windowed_mode) {
        patch_iat_entry("USER32.dll", "GetClientRect", (void*)&detour_GetClientRect, (void**)&g_orig_get_client_rect);
    }
    patch_iat_entry("KERNEL32.dll", "CreateFileA", (void*)&detour_CreateFileA, (void**)&g_orig_cfA);
    patch_iat_entry("KERNEL32.dll", "CreateFileW", (void*)&detour_CreateFileW, (void**)&g_orig_cfW);
    patch_iat_entry("KERNEL32.dll", "GetFileAttributesW", (void*)&detour_GetFileAttributesW, (void**)&g_orig_gfaW);
    patch_iat_entry("KERNEL32.dll", "GetFileAttributesExW", (void*)&detour_GetFileAttributesExW, (void**)&g_orig_gfaExW);
    patch_iat_entry("KERNEL32.dll", "OpenMutexA", (void*)&detour_OpenMutexA, (void**)&g_orig_open_mutexA);
    patch_iat_entry("KERNEL32.dll", "CreateMutexA", (void*)&detour_CreateMutexA, (void**)&g_orig_create_mutexA);

    if (!g_windowed_mode) {
        if (!write_abs_jump((void*)(g_base + RVA_SELECT_DRIVER), (const void*)&detour_select_driver)) return false;
        if (!write_abs_jump((void*)(g_base + RVA_D3D_INIT_DRIVER), (const void*)&detour_d3d_init_driver)) return false;
        if (!write_abs_jump((void*)(g_base + RVA_D3D_INIT_VIDEO), (const void*)&detour_d3d_init_video)) return false;
        if (!write_abs_jump((void*)(g_base + RVA_WIN32_WINDOW_INIT), (const void*)&detour_win32_window_init)) return false;
        if (!write_abs_jump((void*)(g_base + RVA_WIN_SPLASH), (const void*)&detour_win_splash)) return false;
    }
    if (!write_abs_jump((void*)(g_base + RVA_WTX_USER_DIR), (const void*)&detour_wtx_user_dir)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_ACES_ACT_SCENE), (const void*)&detour_act_scene)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_QUIT_GAME), (const void*)&detour_quit_game)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_GUI_LOAD_SCENE), (const void*)&detour_gui_load_scene)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_DO_ENTER_START_LOGOS), (const void*)&detour_do_enter_start_logos)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_SESSION_PARAMS_DUMP), (const void*)&detour_session_params_dump)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_NET_OBSERVER_ON_CONNECT), (const void*)&detour_net_observer_on_connect)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_NET_OBSERVER_ON_DISCONNECT), (const void*)&detour_net_observer_on_disconnect)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_NET_OBSERVER_ON_PACKET), (const void*)&detour_net_observer_on_packet)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_GROUND_UPDATE_CONTROLS), (const void*)&detour_ground_update_controls)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_SEND_GROUND_CONTROLS), (const void*)&detour_send_ground_controls)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_GROUND_DISPATCH_MPI), (const void*)&detour_ground_dispatch_mpi)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_SEND_GROUND_MODELS_DATA), (const void*)&detour_send_ground_models_data)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_RECV_GROUND_MODELS_DATA), (const void*)&detour_recv_ground_models_data)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_ON_PART_DM_STATE_CHANGED), (const void*)&detour_on_part_dm_state_changed)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_DO_PART_DM_GM_ON_HIT), (const void*)&detour_do_part_dm_gm_on_hit)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_MISSION_END_FINALLY), (const void*)&detour_mission_end_finally)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_MP_ON_WIN_OR_FAIL), (const void*)&detour_mp_on_win_or_fail)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_MP_GAME_OVER), (const void*)&detour_mp_game_over)) return false;
    if (!write_abs_jump((void*)(g_base + RVA_ACES_SET_QUIT_TO_DEBRIEFING), (const void*)&detour_set_quit_to_debriefing)) return false;
    if (hook_dsk) {
        if (!write_abs_jump((void*)(g_base + RVA_DASKIES_SHADER_UPDATE), (const void*)(g_trampoline_mem + 1024))) return false;
        log_msg("Guarded daskies shader update (RVA 0x%llX) against null [0x%llX]",
                (unsigned long long)RVA_DASKIES_SHADER_UPDATE, (unsigned long long)RVA_DASKIES_PTR);
    } else {
        log_msg("INFO: daskies_shader_update guard disabled/skipped for 2.63.0.47");
    }
    if (g_windowed_mode) {
        if (!write_abs_jump((void*)(g_base + RVA_LANDMESH_SET_BIOME_VARS), (const void*)&detour_landmesh_set_biome_vars)) return false;
        if (!write_abs_jump((void*)(g_base + RVA_WORLD_RENDERER_RENDER), (const void*)&detour_world_renderer_render)) return false;
        log_msg("Hooked WorldRenderer::render at RVA 0x%llX", (unsigned long long)RVA_WORLD_RENDERER_RENDER);
    }

    void** on_host_ok_slot = (void**)(g_base + RVA_ON_HOST_CONN_OK_VTBL_SLOT);
    if ((uintptr_t)*on_host_ok_slot != (g_base + RVA_ON_HOST_CONN_OK_FN)) {
        log_msg("ON_HOST_CONN_OK vtable slot mismatch: got 0x%llX expected 0x%llX",
                (unsigned long long)(uintptr_t)*on_host_ok_slot,
                (unsigned long long)(g_base + RVA_ON_HOST_CONN_OK_FN));
        return false;
    }
    if (VirtualProtect(on_host_ok_slot, sizeof(void*), PAGE_READWRITE, &oldp)) {
        g_orig_on_host_conn_ok = (OnHostConnOkFn)*on_host_ok_slot;
        *on_host_ok_slot = (void*)&detour_on_host_conn_ok;
        VirtualProtect(on_host_ok_slot, sizeof(void*), oldp, &oldp);
        log_msg("Hooked onHostConnectionOk vtable[1] at RVA 0x%llX", (unsigned long long)RVA_ON_HOST_CONN_OK_VTBL_SLOT);
    } else {
        return false;
    }

    if (g_role == ROLE_HOST) {
        static const uint8_t p_member_guard[6] = {0x0F, 0x87, 0xFD, 0xFD, 0xFF, 0xFF};
        if (!check_prologue(RVA_SRV_START_LOAD_MEMBER_GUARD, p_member_guard, 6)) {
            return false;
        }
        uint8_t* guard_addr = (uint8_t*)(g_base + RVA_SRV_START_LOAD_MEMBER_GUARD);
        if (VirtualProtect(guard_addr, 6, PAGE_EXECUTE_READWRITE, &oldp)) {
            memset(guard_addr, 0x90, 6);
            DWORD dummy = 0;
            VirtualProtect(guard_addr, 6, oldp, &dummy);
            FlushInstructionCache(GetCurrentProcess(), guard_addr, 6);
            log_msg("Patched Host srvDoStartLoading null-memberInfo guard (6 NOPs at RVA 0x%llX)",
                    (unsigned long long)RVA_SRV_START_LOAD_MEMBER_GUARD);
        } else {
            return false;
        }
    }

    if ((g_role == ROLE_HOST || g_role == ROLE_PEER) && !g_respawn_mode) {
        static const uint8_t p_dummy_jmp[6] = {0x0F, 0x85, 0xA0, 0x00, 0x00, 0x00};
        if (!check_prologue(RVA_MISSION_DUMMY_PLANE_JMP, p_dummy_jmp, 6)) {
            return false;
        }
        uint8_t* jmp_addr = (uint8_t*)(g_base + RVA_MISSION_DUMMY_PLANE_JMP);
        if (VirtualProtect(jmp_addr, 6, PAGE_EXECUTE_READWRITE, &oldp)) {
            static const uint8_t jmp_target[6] = {0xE9, 0xA1, 0x00, 0x00, 0x00, 0x90};
            memcpy(jmp_addr, jmp_target, 6);
            DWORD dummy = 0;
            VirtualProtect(jmp_addr, 6, oldp, &dummy);
            FlushInstructionCache(GetCurrentProcess(), jmp_addr, 6);
            log_msg("Patched Mission::load dummy_plane override at RVA 0x%llX -> jmp 0x%llX",
                    (unsigned long long)RVA_MISSION_DUMMY_PLANE_JMP,
                    (unsigned long long)(RVA_MISSION_DUMMY_PLANE_JMP + 5 + 0xA1));
        } else {
            return false;
        }
    }

    if (g_role == ROLE_HOST && g_respawn_mode) {
        static const uint8_t p_gutbn[15] = {
            0x41, 0x57, 0x41, 0x56, 0x56, 0x57, 0x55, 0x53,
            0x48, 0x83, 0xEC, 0x28, 0x44, 0x89, 0xC3
        };
        if (!check_prologue(RVA_GET_UNIT_TYPE_BY_NAME, p_gutbn, 15)) {
            return false;
        }
        uint8_t* gutbn_t = g_trampoline_mem + 1344;
        memcpy(gutbn_t, (const void*)(g_base + RVA_GET_UNIT_TYPE_BY_NAME), 15);
        write_abs_jump(gutbn_t + 15, (const void*)(g_base + RVA_GET_UNIT_TYPE_BY_NAME + 15));
        g_orig_get_unit_type_by_name = (GetUnitTypeByNameFn)(void*)gutbn_t;
        if (!write_abs_jump((void*)(g_base + RVA_GET_UNIT_TYPE_BY_NAME), (const void*)&detour_get_unit_type_by_name)) {
            return false;
        }
        log_msg("Hooked getUnitTypeByName at RVA 0x10C1010 (respawn_mode)");

        static const uint8_t p_iuht[14] = {
            0x41, 0x57, 0x41, 0x56, 0x41, 0x54, 0x56, 0x57,
            0x55, 0x53, 0x48, 0x83, 0xEC, 0x30
        };
        if (!check_prologue(RVA_IS_UNIT_HAS_TAG, p_iuht, 14)) {
            return false;
        }
        uint8_t* iuht_t = g_trampoline_mem + 1408;
        memcpy(iuht_t, (const void*)(g_base + RVA_IS_UNIT_HAS_TAG), 14);
        write_abs_jump(iuht_t + 14, (const void*)(g_base + RVA_IS_UNIT_HAS_TAG + 14));
        g_orig_is_unit_has_tag = (IsUnitHasTagFn)(void*)iuht_t;
        if (!write_abs_jump((void*)(g_base + RVA_IS_UNIT_HAS_TAG), (const void*)&detour_is_unit_has_tag)) {
            return false;
        }
        log_msg("Hooked isUnitHasTag at RVA 0x0FE1500 (respawn_mode)");

        static const uint8_t p_respawn_auth[5] = {0x83, 0xF8, 0x02, 0x72, 0x35};
        if (!check_prologue(RVA_MP_RESPAWN_AUTH_JB - 3, p_respawn_auth, 5)) {
            return false;
        }
        uint8_t* jb_addr = (uint8_t*)(g_base + RVA_MP_RESPAWN_AUTH_JB);
        if (VirtualProtect(jb_addr, 1, PAGE_EXECUTE_READWRITE, &oldp)) {
            *jb_addr = 0xEB;
            DWORD dummy = 0;
            VirtualProtect(jb_addr, 1, oldp, &dummy);
            FlushInstructionCache(GetCurrentProcess(), jb_addr, 1);
            log_msg("Patched Host MP respawn auth gate at RVA 0x1049A2C (72 35 -> EB 35, respawn_mode)");
        } else {
            return false;
        }
    }

    return true;
}

} // namespace

extern "C" BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hinst);
        InitializeCriticalSection(&g_log_cs);
        InitializeCriticalSection(&g_host_mp_cs);
        InitializeCriticalSection(&g_track_cs);
        InitializeCriticalSection(&g_metrics_cs);
        ZeroMemory(g_tracked_units, sizeof(g_tracked_units));
        ZeroMemory(g_host_unit_role_inited_ptr, sizeof(g_host_unit_role_inited_ptr));
        ZeroMemory(g_host_unit_dmode_inited_ptr, sizeof(g_host_unit_dmode_inited_ptr));
        ZeroMemory(g_pid_army, sizeof(g_pid_army));
        ZeroMemory(g_pid_econ_sent, sizeof(g_pid_econ_sent));
        ZeroMemory(g_pid_veh_req, sizeof(g_pid_veh_req));
        ZeroMemory(g_pid_last_pstate, sizeof(g_pid_last_pstate));
        ZeroMemory(g_conn_active, sizeof(g_conn_active));
        ZeroMemory(g_pid_uid, sizeof(g_pid_uid));
        ZeroMemory(g_pid_active, sizeof(g_pid_active));
        ZeroMemory(g_pid_cleaned, sizeof(g_pid_cleaned));
        ZeroMemory(g_pid_disconnect_tick, sizeof(g_pid_disconnect_tick));
        ZeroMemory(g_disconnect_events, sizeof(g_disconnect_events));
        for (size_t i = 0; i < 64; ++i) {
            g_conn_to_pid[i] = -1;
            g_pid_conn_id[i] = -1;
        }
        SYSTEM_INFO si;
        GetSystemInfo(&si);
        g_num_processors = si.dwNumberOfProcessors ? si.dwNumberOfProcessors : 1;
        g_base = (uintptr_t)GetModuleHandleA(NULL);

        if (!GetEnvironmentVariableA("WT_ACES_RUNTIME_DIR", g_runtime_dir, sizeof(g_runtime_dir)) || !g_runtime_dir[0]) {
            strcpy(g_runtime_dir, ".");
        }
        for (char* p = g_runtime_dir; *p; ++p) if (*p == '\\') *p = '/';
        snprintf(g_user_dir, sizeof(g_user_dir), "%s/user", g_runtime_dir);
        snprintf(g_game_logs_dir, sizeof(g_game_logs_dir), "%s/game_logs", g_runtime_dir);
        snprintf(g_cache_dir, sizeof(g_cache_dir), "%s/cache", g_runtime_dir);
        snprintf(g_report_path, sizeof(g_report_path), "%s/a1-probe-report.json", g_runtime_dir);
        snprintf(g_metrics_path, sizeof(g_metrics_path), "%s/metrics.jsonl", g_runtime_dir);
        snprintf(g_graceful_stop_flag_path, sizeof(g_graceful_stop_flag_path), "%s/graceful_stop.flag", g_runtime_dir);
        snprintf(g_control_cmd_path, sizeof(g_control_cmd_path), "%s/control.cmd", g_runtime_dir);
        snprintf(g_live_state_path, sizeof(g_live_state_path), "%s/live_state.json", g_runtime_dir);
        GetEnvironmentVariableA("WT_ACES_MISSION_DESC", g_mission_desc_path, sizeof(g_mission_desc_path));
        if (GetEnvironmentVariableA("WT_ACES_MISSION_OVERRIDE", g_mission_override_path, sizeof(g_mission_override_path)) > 0 && g_mission_override_path[0]) {
            const char* ob = get_basename_u8(g_mission_override_path);
            if (ob) {
                strncpy(g_mission_override_base, ob, sizeof(g_mission_override_base) - 1);
                g_mission_override_base[sizeof(g_mission_override_base) - 1] = '\0';
            }
        }

        char env_buf[128] = {0};
        if (GetEnvironmentVariableA("WT_ACES_ROLE", env_buf, sizeof(env_buf)) > 0) {
            strncpy(g_role_name, env_buf, sizeof(g_role_name) - 1);
            g_role_name[sizeof(g_role_name) - 1] = '\0';
            if (_stricmp(g_role_name, "host") == 0) g_role = ROLE_HOST;
            else if (_stricmp(g_role_name, "peer") == 0) g_role = ROLE_PEER;
            else if (_stricmp(g_role_name, "lobby") == 0) {
                g_role = ROLE_LOBBY;
                g_windowed_mode = true;
            }
        }
        if (GetEnvironmentVariableA("WT_ACES_LOBBY_SERVER_IP", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            strncpy(g_lobby_server_ip, env_buf, sizeof(g_lobby_server_ip) - 1);
            g_lobby_server_ip[sizeof(g_lobby_server_ip) - 1] = '\0';
        }
        if (GetEnvironmentVariableA("WT_ACES_PUBCFG_PORT", env_buf, sizeof(env_buf)) > 0) {
            int pp = atoi(env_buf);
            if (pp > 0 && pp <= 65535) g_pubcfg_port = (uint16_t)pp;
        }
        GetEnvironmentVariableA("WT_ACES_VANILLA_DIR", g_vanilla_dir, sizeof(g_vanilla_dir));
        GetEnvironmentVariableA("WT_ACES_CA_BUNDLE", g_ca_bundle_path, sizeof(g_ca_bundle_path));
        GetEnvironmentVariableA("WT_ACES_RSA_DER_PATH", g_rsa_der_path, sizeof(g_rsa_der_path));
        GetEnvironmentVariableA("WT_ACES_RSA_PEM_PATH", g_rsa_pem_path, sizeof(g_rsa_pem_path));
        if (GetEnvironmentVariableA("WT_ACES_WINDOWED", env_buf, sizeof(env_buf)) > 0) {
            if (g_role == ROLE_PEER && atoi(env_buf) != 0) {
                g_windowed_mode = true;
            }
        }
        if (GetEnvironmentVariableA("WT_ACES_BIND_IP", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            strncpy(g_bind_ip, env_buf, sizeof(g_bind_ip) - 1);
        }
        if (GetEnvironmentVariableA("WT_ACES_CONNECT_IP", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            strncpy(g_connect_ip, env_buf, sizeof(g_connect_ip) - 1);
        }
        if (GetEnvironmentVariableA("WT_ACES_PORT", env_buf, sizeof(env_buf)) > 0) {
            int p = atoi(env_buf);
            if (p > 0 && p <= 65535) g_port = (uint16_t)p;
        }
        if (GetEnvironmentVariableA("WT_ACES_SESSION_ID", env_buf, sizeof(env_buf)) > 0) {
            g_session_id = _strtoui64(env_buf, NULL, 10);
        }
        if (GetEnvironmentVariableA("WT_ACES_ROOM_KEY", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            size_t klen = strlen(env_buf);
            if (klen > sizeof(g_room_key)) klen = sizeof(g_room_key);
            memcpy(g_room_key, env_buf, klen);
        }
        if (GetEnvironmentVariableA("WT_ACES_USER_ID", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            g_user_id = _strtoi64(env_buf, NULL, 10);
        }
        if (GetEnvironmentVariableA("WT_ACES_NICK", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            strncpy(g_nick, env_buf, sizeof(g_nick) - 1);
            g_nick[sizeof(g_nick) - 1] = '\0';
        }
        if (g_role == ROLE_PEER && g_user_id < 0) {
            g_user_id = 1001;
        } else if (g_role == ROLE_HOST) {
            if (g_user_id < 0) g_user_id = 900000;
            if (!g_nick[0]) strcpy(g_nick, "Host");
        }
        if (GetEnvironmentVariableA("WT_ACES_DRIVE_THROTTLE", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            g_drive_throttle = (float)atof(env_buf);
        }
        if (GetEnvironmentVariableA("WT_ACES_DRIVE_STEER", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            g_drive_steer = (float)atof(env_buf);
        }
        if (GetEnvironmentVariableA("WT_ACES_DRIVE_DELAY_SEC", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            g_drive_delay_sec = (float)atof(env_buf);
        }
        if (GetEnvironmentVariableA("WT_ACES_DRIVE_DURATION_SEC", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            g_drive_duration_sec = (float)atof(env_buf);
        }
        if (GetEnvironmentVariableA("WT_ACES_FIRE_DELAY_SEC", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            g_fire_delay_sec = (float)atof(env_buf);
        }
        if (GetEnvironmentVariableA("WT_ACES_FIRE_DURATION_SEC", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            g_fire_duration_sec = (float)atof(env_buf);
        }
        if (GetEnvironmentVariableA("WT_ACES_AIM_TARGET", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            float ax = 0.0f, ay = 0.0f, az = 0.0f;
            if (sscanf(env_buf, "%f,%f,%f", &ax, &ay, &az) == 3) {
                g_has_aim_target = true;
                g_aim_target[0] = ax;
                g_aim_target[1] = ay;
                g_aim_target[2] = az;
            }
        }
        if (GetEnvironmentVariableA("WT_ACES_METRICS_INTERVAL_MS", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            int iv = atoi(env_buf);
            if (iv < 1000) iv = 1000;
            g_metrics_interval_ms = (DWORD)iv;
        }
        if (g_windowed_mode) {
            g_tick_hz = 0;
        } else {
            if (GetEnvironmentVariableA("WT_ACES_TICK_HZ", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
                int thz = atoi(env_buf);
                if (thz <= 0) {
                    g_tick_hz = 0;
                } else {
                    if (thz < 10) thz = 10;
                    if (thz > 240) thz = 240;
                    g_tick_hz = thz;
                }
            } else {
                g_tick_hz = 60;
            }
        }
        if (GetEnvironmentVariableA("WT_ACES_DISCONNECT_CLEANUP_MS", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            g_disconnect_cleanup_ms = atoi(env_buf);
            if (g_disconnect_cleanup_ms < 0) g_disconnect_cleanup_ms = -1;
        }
        if (GetEnvironmentVariableA("WT_ACES_EXIT_ON_SETTLE_MS", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            g_exit_on_settle_ms = atoi(env_buf);
            if (g_exit_on_settle_ms < 0) g_exit_on_settle_ms = -1;
        }
        if (GetEnvironmentVariableA("WT_ACES_RESPAWN_MODE", env_buf, sizeof(env_buf)) > 0 &&
            (strcmp(env_buf, "1") == 0 || _stricmp(env_buf, "true") == 0)) {
            g_respawn_mode = true;
        }
        if (GetEnvironmentVariableA("WT_ACES_ECON_URL", env_buf, sizeof(env_buf)) > 0 && env_buf[0]) {
            strncpy(g_econ_url, env_buf, sizeof(g_econ_url) - 1);
            g_econ_url[sizeof(g_econ_url) - 1] = '\0';
        }
        QueryPerformanceFrequency(&g_qpc_freq);
        if (g_tick_hz > 0) {
            typedef HANDLE (WINAPI *CreateWaitableTimerExWFn)(LPSECURITY_ATTRIBUTES, LPCWSTR, DWORD, DWORD);
            HMODULE k32 = GetModuleHandleA("kernel32.dll");
            CreateWaitableTimerExWFn pCreateEx = k32
                ? (CreateWaitableTimerExWFn)GetProcAddress(k32, "CreateWaitableTimerExW")
                : NULL;
            if (pCreateEx) {
                g_pace_timer = pCreateEx(NULL, NULL, 0x00000002u, TIMER_ALL_ACCESS);
            }
            if (!g_pace_timer) {
                g_pace_timer = CreateWaitableTimerW(NULL, FALSE, NULL);
            }
        }

        char log_path[MAX_PATH];
        if (!GetEnvironmentVariableA("WT_ACES_LOG_PATH", log_path, sizeof(log_path)) || !log_path[0]) {
            snprintf(log_path, sizeof(log_path), "%s/headless.log", g_runtime_dir);
        }
        g_log_file = fopen(log_path, "wb");
        log_msg("wt_aces_headless.dll attached: base=0x%llX role=%s windowed=%d bind=%s connect=%s port=%u sid=%llu uid=%lld nick='%s' runtime='%s' mission_desc='%s' mission_override='%s' metrics_iv_ms=%lu tick_hz=%d pace_timer=%d dc_cleanup_ms=%d exit_settle_ms=%d",
                (unsigned long long)g_base, g_role_name, g_windowed_mode ? 1 : 0, g_bind_ip, g_connect_ip,
                (unsigned)g_port, (unsigned long long)g_session_id,
                (long long)g_user_id, g_nick, g_runtime_dir, g_mission_desc_path,
                g_mission_override_path, (unsigned long)g_metrics_interval_ms,
                g_tick_hz, g_pace_timer ? 1 : 0, g_disconnect_cleanup_ms, g_exit_on_settle_ms);

        if (!g_windowed_mode) {
            init_stub_vtables();
            get_scratch_buf();
        }
        AddVectoredExceptionHandler(1, veh_handler);

        if (!install_hooks()) {
            log_msg("FATAL: hook installation failed");
            return FALSE;
        }
        if (g_role == ROLE_LOBBY) {
            log_msg("All lobby hooks installed cleanly.");
        } else {
            log_msg("All A1 %s hooks installed cleanly.", g_windowed_mode ? "windowed-peer" : "headless");
        }

        g_stop_event = CreateEventA(NULL, TRUE, FALSE, NULL);
        g_report_thread = CreateThread(NULL, 0, report_thread_proc, NULL, 0, NULL);
        write_report_json();
    } else if (reason == DLL_PROCESS_DETACH) {
        if (g_stop_event) {
            SetEvent(g_stop_event);
            if (g_report_thread) {
                WaitForSingleObject(g_report_thread, 1000);
                CloseHandle(g_report_thread);
            }
            CloseHandle(g_stop_event);
        }
        if (g_pace_timer) {
            CloseHandle(g_pace_timer);
            g_pace_timer = NULL;
        }
        write_report_json();
        log_msg("wt_aces_headless.dll detaching.");
        if (g_log_file) {
            fclose(g_log_file);
            g_log_file = NULL;
        }
        DeleteCriticalSection(&g_track_cs);
        DeleteCriticalSection(&g_host_mp_cs);
        DeleteCriticalSection(&g_metrics_cs);
        DeleteCriticalSection(&g_log_cs);
    }
    return TRUE;
}
