// Debug builds only: feature flow tests (tools/rh/test/flow.py).
// The test driver pokes a scenario (gRhFlowCfg) before New Game; RH_FlowSetup (the quickstart RH_TEST_EXTRA hook)
// builds it: options, party, items, flags, vars, badges, money and the start map. RH_FlowProbe runs every frame and
// keeps gRhFlowProbe up to date (screen callbacks, map, position, party, item counts, flags, vars...), which the
// driver reads to check the result of each test.
#include "global.h"
#include "config/rh_test.h"
#if !defined(RELEASE) && defined(RH_FLOW)
#include "rh_internal.h"
#include "event_data.h"
#include "event_object_movement.h"
#include "field_player_avatar.h"
#include "item.h"
#include "main.h"
#include "money.h"
#include "overworld.h"
#include "constants/heal_locations.h"
#include "pokemon.h"
#include "save.h"
#include "script.h"
#include "battle.h"
#include "constants/items.h"
#include "fieldmap.h"
#include "metatile_behavior.h"
#include "constants/metatile_behaviors.h"

enum { FIND_NONE, FIND_SHORE, FIND_BELOW_OBJECT, FIND_GRASS, FIND_FLOOR };

#define RH_FLOW_MAGIC 0x574F4C46 // "FLOW"

struct RhFlowCfg
{
    u32 magic;
    u16 mapGroup, mapNum;        // 0xFFFF = keep the quickstart map
    s16 x, y;
    u8 badges, gender, rerunNewGame, partyCount;
    u16 species[PARTY_SIZE];
    u8 level[PARTY_SIZE];
    u8 hpPercent[PARTY_SIZE];    // 0 = full
    u16 heldItem[PARTY_SIZE];
    u16 moves[PARTY_SIZE][MAX_MON_MOVES];   // 0 = keep the level-up moves
    u16 items[12], itemQty[12];
    u16 settingOff[24];          // 0xFFFF = unused
    u16 settingVal[24];
    u16 flags[8];                // set at start (0 = unused)
    u16 vars[6], varVals[6];
    u32 money;
    u16 probeItems[8];
    u16 probeFlags[16];
    u16 probeVars[6];
    u16 findSpot, findArg;       // FIND_* below: move the player to such a spot once in the field
};

struct RhFlowProbe
{
    u32 frame;
    u32 callback1, callback2;
    u16 mapGroup, mapNum;
    s16 x, y;
    u8 avatarFlags, facing, inBattle, battleOutcome;
    u16 graphicsId, partyCount;
    u16 species[PARTY_SIZE];
    u8 level[PARTY_SIZE];
    u16 hp[PARTY_SIZE], maxHp[PARTY_SIZE];
    u32 money;
    u16 badges, flagBits;        // flagBits: probeFlags[i] -> bit i
    u16 itemCount[8];
    u16 varVal[6];
    u32 settingsHash;
    u16 enemySpecies, flashLevel;
    u8 uiTheme, playerGraphics, saveStatus, gender;
    u32 seed;
    u32 controlsLocked;          // own word: the driver waits on it
    u16 frontObjGfx; u8 moneyMult, pad;       // graphics id of the object the player faces (0xFFFF = none)
};

EWRAM_DATA struct RhFlowCfg gRhFlowCfg = {0};
EWRAM_DATA struct RhFlowProbe gRhFlowProbe = {0};
static EWRAM_DATA bool8 sSpotDone = FALSE;

static bool32 Walkable(s32 x, s32 y)
{
    u32 b;
    if (x < 0 || y < 0 || x >= gMapHeader.mapLayout->width || y >= gMapHeader.mapLayout->height)
        return FALSE;
    b = MapGridGetMetatileBehaviorAt(x + MAP_OFFSET, y + MAP_OFFSET);
    return !MapGridGetCollisionAt(x + MAP_OFFSET, y + MAP_OFFSET) && !MetatileBehavior_IsSurfableWaterOrUnderwater(b)
        && GetObjectEventIdByXY(x + MAP_OFFSET, y + MAP_OFFSET) >= OBJECT_EVENTS_COUNT;
}

// Test spot finder: scans the loaded map and warps the player (same map) to the first spot of the asked kind.
static void FindSpot(void)
{
    struct RhFlowCfg *c = &gRhFlowCfg;
    s32 x, y, i;
    for (y = 1; y < gMapHeader.mapLayout->height - 1; y++)
    {
        for (x = 1; x < gMapHeader.mapLayout->width - 1; x++)
        {
            bool32 ok = FALSE;
            switch (c->findSpot)
            {
            case FIND_SHORE:       // stand on land with surfable water right above
                ok = Walkable(x, y) && MetatileBehavior_IsSurfableWaterOrUnderwater(MapGridGetMetatileBehaviorAt(x + MAP_OFFSET, y - 1 + MAP_OFFSET))
                  && !MapGridGetCollisionAt(x + MAP_OFFSET, y - 1 + MAP_OFFSET);
                break;
            case FIND_GRASS:       // tall grass with tall grass to the right
                ok = Walkable(x, y) && Walkable(x + 1, y)
                  && MetatileBehavior_IsTallGrass(MapGridGetMetatileBehaviorAt(x + MAP_OFFSET, y + MAP_OFFSET))
                  && MetatileBehavior_IsTallGrass(MapGridGetMetatileBehaviorAt(x + 1 + MAP_OFFSET, y + MAP_OFFSET));
                break;
            case FIND_FLOOR:       // plain floor (no special tile) with plain floor all around
                ok = TRUE;
                for (i = 0; i < 5 && ok; i++)
                {
                    s32 dx = (i == 1) - (i == 2), dy = (i == 3) - (i == 4);
                    ok = Walkable(x + dx, y + dy) && MapGridGetMetatileBehaviorAt(x + dx + MAP_OFFSET, y + dy + MAP_OFFSET) == MB_NORMAL;
                }
                break;
            case FIND_BELOW_OBJECT: // stand below an object with this graphics id
                // map templates, not live objects: objects off screen are not spawned yet
                for (i = 0; i < gMapHeader.events->objectEventCount; i++)
                {
                    const struct ObjectEventTemplate *t = &gMapHeader.events->objectEvents[i];
                    if (t->graphicsId == c->findArg && t->x == x && t->y == y - 1 && (t->flagId == 0 || !FlagGet(t->flagId)))
                        ok = Walkable(x, y);
                }
                break;
            }
            if (ok)
            {
                SetWarpDestination(gSaveBlock1Ptr->location.mapGroup, gSaveBlock1Ptr->location.mapNum, WARP_ID_NONE, x, y);
                WarpIntoMap();
                SetMainCallback2(CB2_LoadMap);
                return;
            }
        }
    }
}

void RH_TestSetupLight(void);

void RH_FlowSetup(void)
{
    struct RhFlowCfg *c = &gRhFlowCfg;
    u32 i, j;
    if (c->magic != RH_FLOW_MAGIC)
    {
        RH_TestSetupLight();
        return;
    }
    S->instantText = TRUE;
    for (i = 0; i < ARRAY_COUNT(c->settingOff); i++)
    {
        if (c->settingOff[i] < sizeof(struct RhSettings))
        {
            u8 *p = (u8 *)S + c->settingOff[i];
            p[0] = c->settingVal[i] & 0xFF;
            if (c->settingVal[i] > 0xFF)     // 16-bit fields (offset is even)
                p[1] = c->settingVal[i] >> 8;
        }
    }
    RH_InvalidateSettingsHash();
    gSaveBlock2Ptr->playerGender = c->gender;
    if (c->rerunNewGame)    // give the new-game key items again with this scenario's options
    {
        RemoveBagItem(ITEM_HM_KIT, CountTotalItemQuantityInBag(ITEM_HM_KIT));
        RemoveBagItem(ITEM_RANDOMIZER_SETTINGS, CountTotalItemQuantityInBag(ITEM_RANDOMIZER_SETTINGS));
        RH_OnNewGame();
    }
    for (i = 0; i < 8; i++)
        FlagClear(FLAG_BADGE01_GET + i);
    for (i = 0; i < c->badges && i < 8; i++)
        FlagSet(FLAG_BADGE01_GET + i);
    if (c->partyCount)
    {
        ZeroPlayerPartyMons();
        for (i = 0; i < c->partyCount && i < PARTY_SIZE; i++)
        {
            struct Pokemon mon;
            CreateMon(&mon, c->species[i], c->level[i], 0, OTID_STRUCT_PLAYER_ID);
            GiveMonInitialMoveset(&mon);
            for (j = 0; j < MAX_MON_MOVES; j++)
                if (c->moves[i][j])
                    SetMonMoveSlot(&mon, c->moves[i][j], j);
            if (c->heldItem[i])
                SetMonData(&mon, MON_DATA_HELD_ITEM, &c->heldItem[i]);
            CalculateMonStats(&mon);
            if (c->hpPercent[i])
            {
                u16 hp = GetMonData(&mon, MON_DATA_MAX_HP) * c->hpPercent[i] / 100;
                if (hp == 0)
                    hp = 1;
                SetMonData(&mon, MON_DATA_HP, &hp);
            }
            GiveScriptedMonToPlayer(&mon, PARTY_SIZE);
        }
    }
    else
    {
        RH_TestSetupLight();
    }
    for (i = 0; i < ARRAY_COUNT(c->items); i++)
        if (c->items[i])
            AddBagItem(c->items[i], c->itemQty[i] ? c->itemQty[i] : 1);
    // the real game sets this on entering the player's room (skipped by the test start); whiting out needs it
    SetLastHealLocationWarp(IS_FRLG ? HEAL_LOCATION_PALLET_TOWN : HEAL_LOCATION_OLDALE_TOWN);
    // every trainer counts as beaten, so none walks up and interrupts a field test
    for (i = TRAINER_FLAGS_START; i <= TRAINER_FLAGS_END; i++)
        FlagSet(i);
    for (i = 0; i < ARRAY_COUNT(c->flags); i++)
        if (c->flags[i])
            FlagSet(c->flags[i]);
    for (i = 0; i < ARRAY_COUNT(c->vars); i++)
        if (c->vars[i])
            VarSet(c->vars[i], c->varVals[i]);
    SetMoney(&gSaveBlock1Ptr->money, c->money);
    if (c->mapGroup != 0xFFFF)
    {
        SetWarpDestination(c->mapGroup, c->mapNum, WARP_ID_NONE, c->x, c->y);
        WarpIntoMap();
    }
}

void RH_FlowProbe(void)
{
    struct RhFlowProbe *p = &gRhFlowProbe;
    struct RhFlowCfg *c = &gRhFlowCfg;
    u32 i;
    p->frame++;
    if (c->magic == 0x574F4C46 && c->findSpot && !sSpotDone && gMain.callback2 == CB2_Overworld
     && !ArePlayerFieldControlsLocked() && gSaveBlock1Ptr != NULL)
    {
        sSpotDone = TRUE;
        FindSpot();
    }
    p->callback1 = (u32)gMain.callback1;
    p->callback2 = (u32)gMain.callback2;
    p->inBattle = gMain.inBattle;
    p->saveStatus = gSaveFileStatus;
    if (gSaveBlock1Ptr == NULL || gSaveBlock2Ptr == NULL || gSaveBlock3Ptr == NULL)
        return;
    p->mapGroup = gSaveBlock1Ptr->location.mapGroup;
    p->mapNum = gSaveBlock1Ptr->location.mapNum;
    p->x = gSaveBlock1Ptr->pos.x;
    p->y = gSaveBlock1Ptr->pos.y;
    p->avatarFlags = gPlayerAvatar.flags;
    p->facing = gObjectEvents[gPlayerAvatar.objectEventId].facingDirection;
    p->graphicsId = gObjectEvents[gPlayerAvatar.objectEventId].graphicsId;
    p->battleOutcome = gBattleOutcome;
    p->partyCount = gPlayerPartyCount;
    for (i = 0; i < PARTY_SIZE; i++)
    {
        p->species[i] = GetMonData(&gPlayerParty[i], MON_DATA_SPECIES);
        p->level[i] = GetMonData(&gPlayerParty[i], MON_DATA_LEVEL);
        p->hp[i] = GetMonData(&gPlayerParty[i], MON_DATA_HP);
        p->maxHp[i] = GetMonData(&gPlayerParty[i], MON_DATA_MAX_HP);
    }
    p->enemySpecies = GetMonData(&gParties[B_TRAINER_OPPONENT_A][0], MON_DATA_SPECIES);
    p->money = GetMoney(&gSaveBlock1Ptr->money);
    p->badges = 0;
    for (i = 0; i < 8; i++)
        if (FlagGet(FLAG_BADGE01_GET + i))
            p->badges |= 1 << i;
    p->flagBits = 0;
    for (i = 0; i < ARRAY_COUNT(c->probeFlags); i++)
        if (c->probeFlags[i] && FlagGet(c->probeFlags[i]))
            p->flagBits |= 1 << i;
    for (i = 0; i < ARRAY_COUNT(c->probeItems); i++)
        p->itemCount[i] = c->probeItems[i] ? CountTotalItemQuantityInBag(c->probeItems[i]) : 0;
    for (i = 0; i < ARRAY_COUNT(c->probeVars); i++)
        p->varVal[i] = c->probeVars[i] ? VarGet(c->probeVars[i]) : 0;
    if ((p->frame & 15) == 0)
        p->settingsHash = RH_SettingsHash();
    p->controlsLocked = ArePlayerFieldControlsLocked();
    p->flashLevel = gSaveBlock1Ptr->flashLevel;
    {
        s16 fx, fy;
        u8 id;
        GetXYCoordsOneStepInFrontOfPlayer(&fx, &fy);
        id = GetObjectEventIdByXY(fx, fy);
        p->frontObjGfx = (id < OBJECT_EVENTS_COUNT) ? gObjectEvents[id].graphicsId : 0xFFFF;
        p->moneyMult = (gMain.inBattle && gBattleStruct != NULL) ? gBattleStruct->moneyMultiplier : 0;
    }
    p->uiTheme = S->uiTheme;
    p->playerGraphics = S->playerGraphics;
    p->gender = gSaveBlock2Ptr->playerGender;
    p->seed = S->seed;
}
#endif
