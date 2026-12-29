#pragma once
#include <stddef.h>
#include <stdint.h>

// Verified 2.63.0.47 RVAs (D:\Program Files (x86)\WarThunder\win64\aces.exe,
// size=138400848, SHA-256 DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8)
static const uintptr_t RVA_SELECT_DRIVER               = 0x2EE9250;
static const uintptr_t RVA_D3D_INIT_VIDEO              = 0x2EEAFA0;
static const uintptr_t RVA_D3D_INIT_DRIVER             = 0x2EEB2B0;
static const uintptr_t RVA_WIN32_WINDOW_INIT           = 0x31F7A20;
static const uintptr_t RVA_WIN_SPLASH                  = 0x420A5B0;
static const uintptr_t RVA_WTX_USER_DIR                = 0x4D36D40;
static const uintptr_t RVA_DAGOR_STR_SETSTR            = 0x2EEBED0;
static const uintptr_t RVA_ACES_ACT_SCENE              = 0x0DB0620;
static const uintptr_t RVA_DO_ENTER_START_LOGOS        = 0x0D94D30;
static const uintptr_t RVA_GET_MISSION_TIME            = 0x0D8B690;
static const uintptr_t RVA_QUIT_GAME                   = 0x1025100;
static const uintptr_t RVA_QUIT_GAME_RET               = 0x10251ED;
static const uintptr_t RVA_QUIT_ALREADY_FLAG           = 0x8057CF8;
static const uintptr_t RVA_QUIT_CALLER_SQ              = 0x03054AF;
static const uintptr_t RVA_SQ_FORMAT_STACK             = 0x16CF300;
static const uintptr_t RVA_GUI_LOAD_SCENE              = 0x18E78F0;
static const uintptr_t RVA_DO_START_FLIGHT             = 0x1913210;
static const uintptr_t RVA_SELECT_MISSION              = 0x19132A0;
static const uintptr_t RVA_SELECT_TRAINING_MIS         = 0x1913370;
static const uintptr_t RVA_SESSION_PARAMS_CTOR         = 0x148E220;
static const uintptr_t RVA_SESSION_PARAMS_DUMP         = 0x148E310;
static const uintptr_t RVA_CONNECT_TO_HOST             = 0x0DB50B0;
static const uintptr_t RVA_NET_OBSERVER_ON_CONNECT     = 0x0649FE0;
static const uintptr_t RVA_NET_OBSERVER_ON_DISCONNECT  = 0x064A000;
static const uintptr_t RVA_NET_OBSERVER_ON_PACKET      = 0x064A030;
static const uintptr_t RVA_MP_ON_DISCONNECTED          = 0x0637F50;
static const uintptr_t RVA_ENET_DRIVER_STOP            = 0x3571C40;
static const uintptr_t RVA_DAGOR_FRAME_NO              = 0x8184754;
static const uintptr_t RVA_TQL_MEM_QUOTA_KB            = 0x8198DF4;
static const uintptr_t RVA_PEER_ON_CONNECTED           = 0x148B560;
static const uintptr_t RVA_MPLAYER_SET_CONN_ID         = 0x0614590;
static const uintptr_t RVA_BITSTREAM_WRITE_BITS        = 0x01A3680;
static const uintptr_t RVA_WRITE_COMPRESSED_BLOB       = 0x32549F0;
static const uintptr_t RVA_ENET_DRIVER_SEND            = 0x35736C0;
static const uintptr_t RVA_DATABLOCK_CTOR_EMPTY        = 0x2EEF730;
static const uintptr_t RVA_DATABLOCK_CTOR_FILE         = 0x2EEF830;
static const uintptr_t RVA_DATABLOCK_DTOR              = 0x2EF0310;
static const uintptr_t RVA_DBLK_SAVE_BINARY_FILE       = 0x2F08BE0;
static const uintptr_t RVA_ON_HOST_CONN_OK_VTBL_SLOT   = 0x6CE6F38;
static const uintptr_t RVA_ON_HOST_CONN_OK_FN          = 0x192D990;
static const uintptr_t RVA_MPVAR_ON_CHANGE             = 0x2F5D220;
static const uintptr_t RVA_MPLAYER_SET_STATE           = 0x0614B10;
static const uintptr_t RVA_SRV_START_LOAD_MEMBER_GUARD = 0x0644986;
static const uintptr_t RVA_GROUND_UPDATE_CONTROLS      = 0x0522230;
static const uintptr_t RVA_SEND_GROUND_CONTROLS        = 0x0560390;
static const uintptr_t RVA_GROUND_DISPATCH_MPI         = 0x04CA630;
static const uintptr_t RVA_MISSION_DUMMY_PLANE_JMP     = 0x1403EBA;
static const uintptr_t RVA_UNIT_SET_DELAYED            = 0x0C1DB10;
static const uintptr_t RVA_UNIT_INIT_ROLE              = 0x1130FA0;
static const uintptr_t RVA_GLOBAL_FORCE_LOCAL_ROLE     = 0x803FE6C;
static const uintptr_t RVA_SEND_GROUND_MODELS_DATA     = 0x14BFBF0;
static const uintptr_t RVA_RECV_GROUND_MODELS_DATA     = 0x14CD290;
static const uintptr_t RVA_LANDMESH_SET_BIOME_VARS     = 0x4C22130;
static const uintptr_t RVA_WORLD_RENDERER_RENDER       = 0x1BF5CC0;
static const uintptr_t RVA_DASKIES_SHADER_UPDATE       = 0;         // optional guard disabled unless matched
static const uintptr_t RVA_DASKIES_PTR                 = 0x8164720;
static const uintptr_t RVA_ON_PART_DM_STATE_CHANGED    = 0x0494D00;
static const uintptr_t RVA_DO_PART_DM_GM_ON_HIT        = 0x0D3B440;
static const uintptr_t RVA_DAS_GET_PART_NAME           = 0x0A897C0;
static const uintptr_t RVA_WORLD_AIM_TARGET            = 0x8059780;
static const uintptr_t RVA_GM_SET_DAMAGE_MODE          = 0x04A0EA0;
static const uintptr_t RVA_MISSION_END_FINALLY         = 0x125FC90;
static const uintptr_t RVA_MP_ON_WIN_OR_FAIL           = 0x06326C0;
static const uintptr_t RVA_DECL_MISSION_ON_FLIGHT_START= 0x1327EB0;
static const uintptr_t RVA_MP_GAME_OVER                = 0x1304780;
static const uintptr_t RVA_MSG_F055_VTBL               = 0x6DE02E8;
static const uintptr_t RVA_MSG_F055_SERIALIZE          = 0x0508470;
static const uintptr_t RVA_MPI_SEND                    = 0x2EEDD70;
static const uintptr_t RVA_ACES_SET_QUIT_TO_DEBRIEFING = 0x0D95F40;
static const uintptr_t RVA_MPLAYER_SET_TEAM            = 0x060F810;
static const uintptr_t RVA_ENET_PEER_DISCONNECT        = 0x493B2C0; // void __fastcall (ENetPeer*, uint32_t data)
static const uintptr_t RVA_PROPS_FLUSH_FULL            = 0x031F360; // void __fastcall PropsManager::flushFull(int32_t conn_id, uint8_t is_replay)
static const uintptr_t RVA_ECS_PERFORM_QUERY           = 0x324FE50; // verified from 0x635ECA / 0x638638 / 0x642113
static const uintptr_t RVA_QUERY_GET_ALL_PLAYERS       = 0x802B748; // uint32_t query handle for get_all_players_ecs_query
static const uintptr_t RVA_G_ENTITY_MGR                = 0x8182AF8; // ecs::EntityManager g_entity_mgr

static const uintptr_t RVA_ACES_APP_PTR                = 0x8055338;
static const uintptr_t RVA_LOCAL_HERO_PTR              = 0x80573A8;
static const uintptr_t RVA_MP_PTR                      = 0x802B760;
static const uintptr_t RVA_PLAYERS_ARRAY_PTR           = 0x8029280;
static const uintptr_t RVA_PLAYERS_COUNT               = 0x8029290;
static const uintptr_t RVA_STDMEM_PTR                  = 0x81816D8;
static const uintptr_t RVA_STDMEM_ALLOC_PTR            = 0x81816D0;
static const uintptr_t RVA_CA_PARAMS_CTOR              = 0x0DF8160;
static const uintptr_t RVA_CA_PARAMS_DTOR              = 0x05C4700;
static const uintptr_t RVA_CA_PARAMS_EQ                = 0x0DF6950;
static const uintptr_t RVA_DESERIALIZE_BULLETS         = 0x0DF4C20;
static const uintptr_t RVA_NAMEMAP_STR_HASH            = 0x0275600;
static const uintptr_t RVA_NAMEMAP_ADD_ID              = 0x00ED000;
static const uintptr_t RVA_UNIT_CHANGE_UNIT            = 0x112B730;
static const uintptr_t RVA_UNIT_CHANGE_ASYNC           = 0x112BD80;
static const uintptr_t RVA_UNIT_CHANGE_SYNC_FLAG       = 0x803FE6B;
static const uintptr_t RVA_GET_UNIT_TYPE_BY_NAME       = 0x11F8D00;
static const uintptr_t RVA_IS_UNIT_HAS_TAG             = 0x1116EF0;
static const uintptr_t RVA_GAME_CONFIGS_PTR            = 0x801BF90;
static const uintptr_t RVA_LOAD_CONFIGS_FROM_VROM      = 0x0414410;
static const uintptr_t RVA_MP_RESPAWN_AUTH_JB          = 0x11807B4; // 83 F8 02 72 35 -> EB 35 (ROLE_HOST && g_respawn_mode)
static const uintptr_t RVA_OVERRIDE_UID                = 0x7A79038;
static const uintptr_t RVA_PEER_ROOM_KEY               = 0x80644A4;
static const uintptr_t RVA_PEER_NICK                   = 0x80644B9;
static const uintptr_t RVA_ACTIVE_DRIVER               = 0x7EC7720;
static const uintptr_t RVA_DX11_DESC_TEMPLATE          = 0x7EDCFC4;
static const uintptr_t RVA_D3DI_TABLE                  = 0x8183948;
static const uintptr_t RVA_D3D_DESC_PTR                = 0x8184118; // Driver3dDesc* pointer in 2.63!
static const uintptr_t RVA_D3D_INITED_FLAG1            = 0x823E218;
static const uintptr_t RVA_D3D_INITED_FLAG2            = 0x823DD30;
static const uintptr_t RVA_D3D_INITED_FLAG3            = 0x8264130;
static const uintptr_t RVA_DX11_INITED_DWORD           = 0x824148C;
static const uintptr_t RVA_DX11_INITED_BYTE            = 0x82414B0;
static const uintptr_t RVA_LOADING_JOB_PTR             = 0x8061EE8;

static const uintptr_t RVA_IAT_CREATE_WND_A            = 0x7A21D00;
static const uintptr_t RVA_IAT_CREATE_WND_W            = 0x7A21D08;

// Verified 2.63.0.47 RSA-2048 SubjectPublicKeyInfo offsets in .rdata
static const uintptr_t RVA_RSA_PUBKEY_DER              = 0x7235430; // 294 bytes DER
static const uintptr_t RVA_RSA_PUBKEY_PEM              = 0x72E8050; // 450 bytes PEM (+ '\n' or '\0')

// Verified 2.63.0.47 settings.blk booleans (official online client already has 0x00)
static const uintptr_t RVA_FORCE_DISABLE_NET           = 0x1024E27;
static const uintptr_t RVA_FORCE_OFFLINE_CFG           = 0x1024E4E;
static const uintptr_t RVA_SQ_IS_OFFLINE_BOOL          = 0x157D236; // WTX-only legacy offset (skipped on official)

// Verified 2.63.0.47 protocol & table constants
static const uint16_t WT_PROTO_VER_0X57                = 0x4657;
static const uint8_t  WT_PKT_JOIN_REPLY                = 0x5A; // was 0x57 in 2.61
static const uint8_t  WT_PKT_TIME_SYNC                 = 0x5B; // was 0x58 in 2.61
static const uint8_t  WT_PKT_JOIN_REQUEST              = 0x63; // was 0x60 in 2.61
static const uint8_t  WT_PKT_MPI                       = 0x66; // was 0x63 in 2.61
static const uint32_t DRV_DX11                         = 0x31315844; // 'DX11'
static const size_t   D3DI_SLOT_COUNT                  = 249;        // slot 249=driverName, 250=Driver3dDesc*
static const size_t   D3D_DESC_SIZE                    = 0xD0;

// Verified 2.63.0.47 Unit / GroundModel / GroundPhys struct offsets
static const size_t OFF_UNIT_CA_PARAMS                 = 0x9B8;
static const size_t OFF_UNIT_TM                        = 0xC4C;
static const size_t OFF_UNIT_F90                       = 0xF08;
static const size_t OFF_UNIT_OWNER_PLAYER              = 0xF10;
static const size_t OFF_UNIT_ARMY                      = 0xF88;
static const size_t OFF_UNIT_U1018                     = 0xF90;
static const size_t OFF_UNIT_INFO                      = 0xF98;
static const size_t OFF_UNIT_DM                        = 0x1010;
static const size_t OFF_UNIT_WEAPONS                   = 0x1038;
static const size_t OFF_GM_DAMAGE_MODE                 = 0x222C;
static const size_t OFF_GM_FIRE_MASK                   = 0x2A18;
static const size_t OFF_GM_PHYS                        = 0x39D0;
static const size_t OFF_PHYS_PRODUCED_CT               = 0x3460;
static const size_t OFF_PHYS_TRIG0                     = 0x346C;
static const size_t OFF_PHYS_TRIG8                     = 0x348C;
static const size_t OFF_PHYS_AXES                      = 0x34A4;
static const size_t OFF_PHYS_CRUISE                    = 0x34BA;
static const size_t OFF_PHYS_THROTTLE_F                = 0x34E4;
static const size_t OFF_PHYS_STEER_F                   = 0x34E8;
static const size_t OFF_DM_DATA                        = 0x3D0;
static const size_t OFF_DMDATA_PARTS                   = 0x4A8; // dm + 0x878 (was 0x2C0 in 2.61)
static const size_t OFF_DMDATA_PCOUNT                  = 0x4B0; // dm + 0x880 (was 0x2C8 in 2.61)
static const size_t OFF_MPLAYER_RESPAWN_BASE           = 0xC10; // was 0xBD8 in 2.61
