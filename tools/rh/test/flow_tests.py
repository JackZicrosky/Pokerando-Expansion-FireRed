# Feature flow tests for tools/rh/test/flow.py. Each test: name, scenario (see pack_cfg), script (harness lines +
# @boot / @probe NAME / @shot NAME / @until_cb CB2 FRAMES / @field), check(snaps) -> None/True or a failure reason.

KEY = ['ITEM_HM_KIT', 'ITEM_RANDOMIZER_SETTINGS', 'ITEM_INFINITE_CANDY', 'ITEM_HEALING_KIT', 'ITEM_RARE_CANDY',
       'ITEM_MEGA_RING', 'ITEM_Z_POWER_RING', 'ITEM_POKE_BALL']

def P(*keys, n=4, w=20):
    """press each key (hold n frames), then wait w frames"""
    out = []
    for k in keys:
        out += ['press %s %d' % (k, n), 'wait %d' % w]
    return out

def open_start():
    return ['@field 900', 'wait 20'] + P('S', w=30)

def open_bag(moves=('D',)):
    # start menu without the Pokedex flag: POKEMON, BAG, PLAYER, SAVE, OPTION, EXIT; the cursor remembers its row
    return open_start() + P(*moves) + P('A') + ['@until_cb CB2_BagMenuRun 300', 'wait 40']

def use_key_item(index):
    """bag open on the Items pocket -> Key Items (D-pad Left) -> item #index -> USE"""
    return P('L', w=30) + P(*(['D'] * index)) + P('A') + P('A', w=90)

def close_bag():
    return P('B', w=60) + P('B', w=30) + ['@field 600']

def walk(key, frames):
    return ['press %s %d' % (key, frames), 'wait 20']

def field_after_boot():
    """after a spot-finder teleport: wait for the field again"""
    return ['wait 30', '@field 900', 'wait 30']

def need(cond, why):
    if not cond:
        raise AssertionError(why)

def tests(FRLG, C):
    T = []

    def t(name, scenario, script, check, games='both', **kw):
        if games != 'both' and (games == 'frlg') != FRLG:
            return
        sc = dict(scenario)
        sc['flags'] = list(sc.get('flags', [])) + ['FLAG_SYS_POKEMON_GET']
        sc.setdefault('probeItems', KEY)
        T.append(dict(name=name, scenario=sc, script=script, check=check, **kw))

    def chk(fn):
        def wrapped(s):
            try:
                return fn(s)
            except AssertionError as e:
                return str(e)
        return wrapped

    ALL_HMS = (['ITEM_HM01', 'ITEM_HM02', 'ITEM_HM03', 'ITEM_HM04', 'ITEM_HM05', 'ITEM_HM06', 'ITEM_HM07']
               + ([] if FRLG else ['ITEM_HM08']))
    HM_SETUP = dict(badges=8, settings={'fullHMCompat': 1}, items=ALL_HMS,
                    party=[('SPECIES_MEW', 50), ('SPECIES_PIDGEOT', 50)])
    TOWN = 'MAP_PALLET_TOWN' if FRLG else 'MAP_OLDALE_TOWN'
    TOWN_POS = (12, 12) if FRLG else (10, 10)

    # ------------------------------------------------------------ new game / key items
    @chk
    def c_newgame(s):
        a = s['start']
        need(a.cb2 == 'CB2_Overworld', 'not in the field: ' + a.cb2)
        need(a['items']['ITEM_HM_KIT'] == 1 and a['items']['ITEM_RANDOMIZER_SETTINGS'] == 1, 'key items: %s' % a['items'])
        need(a['items']['ITEM_INFINITE_CANDY'] == 1 and a['items']['ITEM_HEALING_KIT'] == 1, 'Nuzlocke items: %s' % a['items'])
    t('newgame_key_items_nuzlocke', dict(settings={'nuzlocke': 1}, rerunNewGame=1, party=[('SPECIES_BULBASAUR', 20)]),
      ['@boot', '@probe start'], c_newgame)

    @chk
    def c_newgame_plain(s):
        a = s['start']
        need(a['items']['ITEM_HM_KIT'] == 1 and a['items']['ITEM_RANDOMIZER_SETTINGS'] == 1, 'key items: %s' % a['items'])
        need(a['items']['ITEM_INFINITE_CANDY'] == 0 and a['items']['ITEM_HEALING_KIT'] == 0, 'Nuzlocke items without Nuzlocke: %s' % a['items'])
    t('newgame_key_items_plain', dict(settings={'nuzlocke': 0}, rerunNewGame=1, party=[('SPECIES_BULBASAUR', 20)]),
      ['@boot', '@probe start'], c_newgame_plain)

    # ------------------------------------------------------------ Healing Kit
    @chk
    def c_heal(s):
        a, b = s['before'], s['after']
        need(a.hp[0] < a.maxHp[0], 'setup: party not hurt')
        need(b.hp[:2] == b.maxHp[:2], 'not healed: %s/%s' % (b.hp[:2], b.maxHp[:2]))
        need(b.cb2 == 'CB2_BagMenuRun', 'left the bag: ' + b.cb2)
        need(b['items']['ITEM_HEALING_KIT'] == 1, 'Healing Kit used up')
    t('healing_kit_bag', dict(party=[('SPECIES_BULBASAUR', 20, {'hp': 30}), ('SPECIES_PIDGEY', 18, {'hp': 10})],
                              items=['ITEM_HEALING_KIT']),
      ['@boot', '@probe before'] + open_bag() + use_key_item(2) + ['wait 60', '@shot heal', '@probe after'], c_heal)

    @chk
    def c_heal_sel(s):
        b = s['after']
        need(b.hp[:2] == b.maxHp[:2], 'not healed: %s/%s' % (b.hp[:2], b.maxHp[:2]))
        need(b.cb2 == 'CB2_Overworld' and b.controlsLocked == 0, 'not back in the field: %s locked=%d' % (b.cb2, b.controlsLocked))
    t('healing_kit_registered', dict(party=[('SPECIES_BULBASAUR', 20, {'hp': 30}), ('SPECIES_PIDGEY', 18, {'hp': 10})],
                                     items=['ITEM_HEALING_KIT']),
      ['@boot'] + open_bag() + P('L', w=30) + P('D', 'D') + P('A') + P('R') + P('A', w=40) + close_bag()
      + P('s', w=90) + ['@field 300', '@shot heal_sel', '@probe after'], c_heal_sel)

    # ------------------------------------------------------------ Infinite Candy (+ evolution, + Change Impossible Evos)
    @chk
    def c_candy(s):
        a, b = s['before'], s['after']
        need(b.level[0] == a.level[0] + 1, 'level %d -> %d' % (a.level[0], b.level[0]))
        need(b['items']['ITEM_INFINITE_CANDY'] == 1, 'candy used up')
    t('infinite_candy', dict(party=[('SPECIES_PIDGEY', 10)], items=['ITEM_INFINITE_CANDY']),
      ['@boot', '@probe before'] + open_bag() + use_key_item(2) + P('A', w=60) + P('B', w=40) + P('B', w=40)
      + ['@shot candy', '@probe after'], c_candy)

    def evolve_with_candy():
        return (open_bag() + use_key_item(2) + P('A', w=60) * 5
                + ['@until_cb CB2_EvolutionSceneUpdate 600', 'wait 60'] + P('A', w=60) * 16 + ['@shot evo', '@probe after'])

    @chk
    def c_evo(s):
        need(s['after'].species[0] == C['SPECIES_CHARMELEON'], 'species %d (no evolution)' % s['after'].species[0])
    t('candy_evolution', dict(party=[('SPECIES_CHARMANDER', 15)], items=['ITEM_INFINITE_CANDY'],
                              settings={'evolutions': 0}), ['@boot'] + evolve_with_candy(), c_evo)

    @chk
    def c_impossible(s):
        need(s['after'].species[0] == C['SPECIES_GENGAR'], 'Haunter did not evolve (species %d)' % s['after'].species[0])
    t('change_impossible_evos', dict(party=[('SPECIES_HAUNTER', 60)], items=['ITEM_INFINITE_CANDY'],
                                     settings={'evolutions': 0, 'evoChangeImpossible': 1}),
      ['@boot'] + evolve_with_candy(), c_impossible)

    # ------------------------------------------------------------ HM Kit
    @chk
    def c_hmmsg(s):
        need(s['msg'].cb2 == 'CB2_BagMenuRun' and s['after'].cb2 == 'CB2_BagMenuRun',
             'not in the bag: %s / %s' % (s['msg'].cb2, s['after'].cb2))
    t('hm_kit_message', dict(party=[('SPECIES_PIDGEY', 10)]),
      ['@boot'] + open_bag() + use_key_item(0) + ['wait 60', '@shot hm_p1'] + P('A', w=40) + ['@shot hm_p2', '@probe msg']
      + P('A', w=40) + ['@shot hm_closed', '@probe after'], c_hmmsg)

    @chk
    def c_fly(s):
        need(s['flymap'].cb2 in ('CB2_FlyMap', 'CB2_OpenFlyMap'), 'fly map not shown: ' + s['flymap'].cb2)
        need(s['after'].cb2 == 'CB2_Overworld', 'not in the field: ' + s['after'].cb2)
        need(s['after'].map != s['before'].map, 'did not fly anywhere: %s' % (s['after'].map,))
    t('hm_kit_fly', dict(HM_SETUP, map=TOWN, pos=TOWN_POS, flags=(['FLAG_WORLD_MAP_VIRIDIAN_CITY', 'FLAG_WORLD_MAP_PALLET_TOWN'] if FRLG
                                                                   else ['FLAG_VISITED_LITTLEROOT_TOWN', 'FLAG_VISITED_OLDALE_TOWN'])),
      ['@boot', '@probe before'] + open_bag() + use_key_item(0) + ['wait 120', '@probe flymap', '@shot flymap']
      + P(*(['U'] * 3 if FRLG else ['D'] * 2), w=20) + ['@shot flysel'] + P('A', w=200) + ['@field 900', '@shot flown', '@probe after'], c_fly)

    @chk
    def c_surf(s):
        need(s['after'].avatarFlags & 8, 'not surfing: avatar flags %#x' % s['after'].avatarFlags)
    REPEL = {'VAR_REPEL_STEP_COUNT': 250}   # a lv50 lead: no wild Pokemon while surfing
    def surf_attempt():
        # face the water, answer the prompt; B closes whatever a wandering NPC may have started (run twice)
        return walk('U', 4) + P('A', w=60) * 3 + ['wait 200'] + P('B', w=30) * 3
    surf_map = 'MAP_CERULEAN_CITY' if FRLG else 'MAP_PETALBURG_CITY'
    t('hm_kit_surf', dict(HM_SETUP, map=surf_map, pos=(5, 5), find=('shore',), vars=REPEL),
      ['@boot'] + field_after_boot() + surf_attempt() * 2 + ['@field 600']
      + walk('U', 20) + ['@shot surf', '@probe after'], c_surf)

    def obstacle(name, mapname, gfx):
        @chk
        def c(s):
            need(s['before'].frontObjGfx == C[gfx], 'setup: not facing the %s (front object %d)' % (name, s['before'].frontObjGfx))
            if name == 'boulder':
                need(s['after'].y < s['before'].y, 'boulder not pushed (player y %d -> %d)' % (s['before'].y, s['after'].y))
            else:   # Rock Smash may start a wild battle right away
                need(s['after'].frontObjGfx != C[gfx] or s['after'].inBattle, '%s still there' % name)
        script = (['@boot'] + field_after_boot() + walk('U', 3) + ['@probe before'] + P('A', w=60) * 4 + ['wait 100'] + P('A', w=60) * 2 + ['wait 100'])
        if name == 'boulder':
            script += ['@field 600'] + walk('U', 40) + ['wait 60']
        t('hm_kit_' + name, dict(HM_SETUP, map=mapname, pos=(5, 5), find=('below', gfx)), script + ['@shot ' + name, '@probe after'], c)
    obstacle('cut', 'MAP_CERULEAN_CITY' if FRLG else 'MAP_ROUTE103', 'OBJ_EVENT_GFX_CUTTABLE_TREE' + ('_FRLG' if FRLG else ''))
    obstacle('rocksmash', 'MAP_MT_EMBER_EXTERIOR' if FRLG else 'MAP_ROUTE111', 'OBJ_EVENT_GFX_BREAKABLE_ROCK' + ('_FRLG' if FRLG else ''))
    obstacle('boulder', 'MAP_MT_EMBER_EXTERIOR' if FRLG else 'MAP_FIERY_PATH', 'OBJ_EVENT_GFX_PUSHABLE_BOULDER' + ('_FRLG' if FRLG else ''))

    @chk
    def c_flash(s):
        need(s['after'].flags['FLAG_SYS_USE_FLASH'], 'Flash not used')
        need(s['after'].cb2 == 'CB2_Overworld', 'not in the field: ' + s['after'].cb2)
    t('hm_kit_flash', dict(HM_SETUP, map='MAP_ROCK_TUNNEL_1F' if FRLG else 'MAP_GRANITE_CAVE_B1F', pos=(5, 5), find=('floor',),
                           probeFlags=['FLAG_SYS_USE_FLASH']),
      ['@boot'] + field_after_boot() + open_bag() + use_key_item(0) + ['wait 300', '@field 900', '@shot flash', '@probe after'], c_flash)

    # ------------------------------------------------------------ Randomizer Settings key item
    def open_rs(moves=('D',)):
        return open_bag(moves) + use_key_item(1) + P('A', w=40) * 4 + ['wait 40'] + P('A', w=60) + ['@until_cb RhMenu_MainCB2 600', 'wait 60']

    @chk
    def c_rs_exit(s):
        need(s['menu'].cb2 == 'RhMenu_MainCB2', 'menu not open: ' + s['menu'].cb2)
        need(s['after'].cb2 == 'CB2_Overworld', 'not back in the field: ' + s['after'].cb2)
        need(s['after'].settingsHash == s['before'].settingsHash, 'settings changed on Exit')
    t('randomizer_settings_exit', dict(party=[('SPECIES_PIDGEY', 10)]),
      ['@boot', 'wait 20', '@probe before'] + open_rs() + ['@shot rs_menu', '@probe menu'] + P('B', w=40) + P('A', w=120)
      + ['@field 900', 'wait 30', '@probe after'], c_rs_exit)

    @chk
    def c_rs_apply(s):
        need(s['after'].uiTheme == 2, 'UI theme not applied: %d' % s['after'].uiTheme)
        need(s['after'].cb2 == 'CB2_Overworld', 'not back in the field: ' + s['after'].cb2)
    # SELECT = section menu; Misc. Tweaks is the 3rd section from the bottom (Misc, Codes, Begin); UI Theme is its 1st row
    t('randomizer_settings_apply', dict(party=[('SPECIES_PIDGEY', 10)]),
      ['@boot'] + open_rs() + P('l', w=30) * 3 + ['@shot rs_misc'] + P('R', w=20) + P('R', w=20) + ['@shot rs_theme']
      + P('S', w=40) + ['@shot rs_apply'] + P('A', w=40) + P('A', w=120) + ['@field 900', 'wait 30', '@shot rs_after', '@probe after'],
      c_rs_apply)

    # ------------------------------------------------------------ save, continue, Reset The Run
    def save_game():
        return open_start() + P('D', 'D', 'D') + P('A', w=40) + P('A', w=60) + P('A', w=200) + P('A', w=60) + P('B', w=40) + ['@field 600']

    @chk
    def c_continue(s):
        a, b = s['saved'], s['continued']
        need(b.cb2 == 'CB2_Overworld', 'not in the field after Continue: ' + b.cb2)
        need(b.map == a.map and (b.x, b.y) == (a.x, a.y), 'different place: %s %s vs %s %s' % (a.map, (a.x, a.y), b.map, (b.x, b.y)))
        need(b.species[:2] == a.species[:2], 'party differs')
        need(b['items']['ITEM_RANDOMIZER_SETTINGS'] == 1, 'Randomizer Settings missing')
    t('save_and_continue', dict(party=[('SPECIES_PIDGEY', 10), ('SPECIES_RATTATA', 7)]),
      ['@boot'] + walk('R', 10) + save_game() + ['@probe saved', 'press ABSs 4', 'wait 10', '@cfg', 'wait 290'] + P('A', w=150) * 6
      + ['@field 1200', 'wait 30', '@shot continued', '@probe continued'], c_continue, save='continue.sav', freshSave=True)

    @chk
    def c_reset(s):
        need(s['intro'].cb2 not in ('CB2_Overworld', 'RhMenu_MainCB2'), 'no new game intro: ' + s['intro'].cb2)
        need(s['intro'].saveStatus == 0, 'save not erased (status %d)' % s['intro'].saveStatus)
    t('reset_the_run', dict(party=[('SPECIES_PIDGEY', 10)]),
      ['@boot'] + save_game() + open_rs(('U', 'U')) + P('U', w=20) + ['@shot rr_row'] + P('A', w=40) + ['@shot rr_q1'] + P('L', w=20)
      + P('A', w=60) + ['@shot rr_q2'] + P('L', w=20) + P('A', w=200) + ['@shot rr_done'] + P('S', w=60) + P('A', w=60) + ['wait 300', '@shot rr_intro', '@probe intro'],
      c_reset, save='reset.sav', freshSave=True)

    # ------------------------------------------------------------ Mom gives the rings (+ Running Shoes)
    @chk
    def c_mom(s):
        a = s['after']
        need(a['items']['ITEM_MEGA_RING'] == 1 and a['items']['ITEM_Z_POWER_RING'] == 1, 'rings: %s' % a['items'])
        need(a.flags['FLAG_SYS_B_DASH'], 'no Running Shoes')
        need(a.vars['VAR_RH_MOM_GAVE_RINGS'] == 1, 'var not set')
    if FRLG:
        t('mom_gives_rings', dict(party=[('SPECIES_PIDGEY', 10)], map='MAP_PALLET_TOWN_PLAYERS_HOUSE_1F', pos=(8, 2),
                                  vars={'VAR_RH_MOM_GAVE_RINGS': 0}, probeFlags=['FLAG_SYS_B_DASH'], probeVars=['VAR_RH_MOM_GAVE_RINGS']),
          ['@boot'] + P('A', w=60) * 25 + ['@field 600', '@shot mom', '@probe after'], c_mom, games='frlg')
    else:
        # Emerald: Mom gives the rings + shoes at home, right after the Petalburg Gym TV report
        t('mom_gives_rings', dict(party=[('SPECIES_PIDGEY', 10)], map='MAP_LITTLEROOT_TOWN_MAYS_HOUSE_1F', pos=(2, 2), gender=1,
                                  vars={'VAR_RH_MOM_GAVE_RINGS': 0, 'VAR_LITTLEROOT_INTRO_STATE': 6},
                                  probeFlags=['FLAG_SYS_B_DASH'], probeVars=['VAR_RH_MOM_GAVE_RINGS']),
          ['@boot'] + P('A', w=60) * 40 + ['@field 600', '@shot mom', '@probe after'], c_mom, games='emerald')

    # ------------------------------------------------------------ running (Running Shoes indoors / Run Without Shoes)
    def c_run(expect_fast):
        @chk
        def c(s):
            moved = abs(s['after'].x - s['before'].x)
            need(moved >= 6 if expect_fast else moved <= 4, 'moved %d tiles holding B (expected %s)' % (moved, 'running' if expect_fast else 'walking'))
        return c
    indoor = 'MAP_VIRIDIAN_CITY_POKEMON_CENTER_1F' if FRLG else 'MAP_OLDALE_TOWN_POKEMON_CENTER_1F'
    t('run_indoors_with_shoes', dict(party=[('SPECIES_PIDGEY', 10)], map=indoor, pos=(2, 6), flags=['FLAG_SYS_B_DASH']),
      ['@boot', '@probe before', 'press BR 60', 'wait 30', '@probe after'], c_run(True))
    t('run_without_shoes_option', dict(party=[('SPECIES_PIDGEY', 10)], settings={'runWithoutShoes': 1}),
      ['@boot', '@probe before', 'press BR 60', 'wait 30', '@probe after'], c_run(True))
    t('no_shoes_walks', dict(party=[('SPECIES_PIDGEY', 10)], settings={'runWithoutShoes': 0}),
      ['@boot', '@probe before', 'press BR 60', 'wait 30', '@probe after'], c_run(False))

    # ------------------------------------------------------------ wild battle (randomized), whiteout
    def grass_battle():
        return ['@boot'] + field_after_boot() + (['press R 16', 'press L 16'] * 40) + ['wait 1']

    @chk
    def c_wild(s):
        a = s['battle']
        need(a.inBattle, 'no wild battle')
        need(a.enemySpecies != 0, 'no enemy')
        need(a.enemySpecies not in VANILLA_ROUTE1, 'enemy %d is a vanilla encounter (not randomized)' % a.enemySpecies)
    route = 'MAP_ROUTE1' if FRLG else 'MAP_ROUTE101'
    VANILLA_ROUTE1 = [C[x] for x in (['SPECIES_PIDGEY', 'SPECIES_RATTATA'] if FRLG else
                                     ['SPECIES_ZIGZAGOON', 'SPECIES_WURMPLE', 'SPECIES_POOCHYENA'])]
    t('wild_battle_randomized', dict(party=[('SPECIES_MEW', 50)], map=route, pos=(5, 5), find=('grass',),
                                     settings={'enabled': 1, 'wild': 1}),
      grass_battle() + ['wait 300', '@shot wild', '@probe battle'], c_wild)

    @chk
    def c_whiteout(s):
        a = s['after']
        need(a.cb2 == 'CB2_Overworld' and not a.inBattle, 'not back in the field: ' + a.cb2)
        need(a.hp[0] == a.maxHp[0], 'party not healed after whiting out')
        need(a.map != s['start'].map, 'still on the route')
    t('whiteout', dict(party=[('SPECIES_MAGIKARP', 2, {'hp': 1, 'moves': ['MOVE_SPLASH']})], map=route, pos=(5, 5),
                       find=('grass',), settings={'enabled': 1, 'wild': 1, 'wildLevelModOn': 1, 'wildLevelMod': 100}),
      grass_battle() + ['@probe start'] + P('A', w=40) * 160 + P('B', w=40) * 15 + ['@field 2400', 'wait 30', '@shot whiteout', '@probe after'], c_whiteout)

    # ------------------------------------------------------------ Amulet Coin + Luck Incense stack (x2 each, x4 both)
    @chk
    def c_prize(s):
        need(s['lead'].inBattle, 'no battle')
        need(s['lead'].moneyMult == 2, 'Amulet Coin lead: prize x%d (expected x2)' % s['lead'].moneyMult)
        need(s['switched'].species[0] == C['SPECIES_PIDGEOT'] or s['switched'].moneyMult == 4,
             'switch did not happen')
        need(s['switched'].moneyMult == 4, 'Amulet Coin + Luck Incense: prize x%d (expected x4)' % s['switched'].moneyMult)
    t('prize_money_stacking', dict(party=[('SPECIES_MEW', 50, {'item': 'ITEM_AMULET_COIN'}),
                                          ('SPECIES_PIDGEOT', 50, {'item': 'ITEM_LUCK_INCENSE'})],
                                   map=route, pos=(5, 5), find=('grass',), settings={'enabled': 1, 'wild': 1}),
      grass_battle() + ['wait 200'] + P('B', w=60) * 6 + ['@shot prize_menu', '@probe lead'] + P('D', w=20) + P('A', w=120)
      + P('R', w=30) + P('A', w=60) + P('A', w=200) + P('B', w=60) * 4 + ['@shot prize_switch', '@probe switched'], c_prize)

    # ------------------------------------------------------------ Infinitely Reusable TMs
    def c_tm(reusable):
        @chk
        def c(s):
            need(s['after']['items']['ITEM_TM06'] == (1 if reusable else 0),
                 'TM count %d after teaching (reusable=%d)' % (s['after']['items']['ITEM_TM06'], reusable))
        return c
    for reusable in (1, 0):
        t('tm_reusable_%d' % reusable, dict(party=[('SPECIES_MEW', 5)], items=['ITEM_TM06'], settings={'reusableTMs': reusable},
                                           probeItems=['ITEM_TM06']),
          ['@boot'] + open_bag() + P('L', w=30) * 3 + ['@shot tm_pocket'] + P('A', w=30) + P('A', w=90) + P('A', w=60) * 3
          + ['@shot tm_party'] + P('A', w=90) + P('A', w=60) * 6 + ['@shot tm_done', '@probe after'], c_tm(reusable))

    # ------------------------------------------------------------ Poke Mart purchase (randomized / progressive stock)
    @chk
    def c_mart(s):
        need(s['after'].money < s['before'].money, 'nothing bought (money %d -> %d)' % (s['before'].money, s['after'].money))
    mart = 'MAP_PEWTER_CITY_MART' if FRLG else 'MAP_OLDALE_TOWN_MART'
    clerk = 'OBJ_EVENT_GFX_CLERK' if not FRLG else 'OBJ_EVENT_GFX_CLERK_FRLG' if 'OBJ_EVENT_GFX_CLERK_FRLG' in C.raw else 'OBJ_EVENT_GFX_CLERK'
    t('mart_buy', dict(party=[('SPECIES_PIDGEY', 10)], map=mart, pos=(4, 3) if FRLG else (3, 3), money=50000),
      ['@boot', '@probe before'] + walk('L', 1) + ['@shot mart0'] + P('A', w=60) + P('A', w=60) + ['@shot mart1']
      + P('A', w=40) + P('A', w=40) + P('A', w=60) + P('A', w=60) + ['wait 30'] + P('A', w=60) * 2 + P('B', w=40) * 4 + ['@shot mart2', '@probe after'], c_mart)

    # ------------------------------------------------------------ menus in every UI theme (no crash, right screen)
    for theme in (0, 1, 2):
        @chk
        def c_theme(s, theme=theme):
            need(s['bag'].cb2 == 'CB2_BagMenuRun', 'bag: ' + s['bag'].cb2)
            need(s['party'].cb2 not in ('CB2_Overworld',), 'party menu: ' + s['party'].cb2)
            need(s['end'].cb2 == 'CB2_Overworld', 'end: ' + s['end'].cb2)
        t('ui_theme_%d_menus' % theme, dict(party=[('SPECIES_BULBASAUR', 20), ('SPECIES_PIDGEY', 18)], settings={'uiTheme': theme},
                                           flags=['FLAG_SYS_POKEDEX_GET']),
          ['@boot'] + open_start() + ['@shot t%d_start' % theme] + P('D') + P('A', w=90) + ['@shot t%d_party' % theme, '@probe party']
          + P('A', w=30) + P('A', w=90) + ['@shot t%d_summary' % theme] + P('B', w=90) * 4 + ['@field 600']
          + open_start() + P('D') + P('A', w=90) + ['@shot t%d_bag' % theme, '@probe bag'] + P('B', w=90) * 3 + ['@field 600']
          + open_start() + P('D') + P('A', w=90) + ['@shot t%d_card' % theme] + P('B', w=90) * 3 + ['@field 600']
          + open_start() + P('D', 'D') + P('A', w=90) + ['@shot t%d_options' % theme] + P('B', w=90) * 3 + ['@field 600']
          + open_start() + P('U', 'U', 'U', 'U', 'U') + P('A', w=90) + ['@shot t%d_dex' % theme] + P('B', w=90) * 4 + ['@field 600', '@probe end'], c_theme)

    # ------------------------------------------------------------ custom player graphics packs: walk, run, surf, bike
    for pack in range(1, 15):
        @chk
        def c_pack(s, pack=pack):
            for k in ('walk', 'surf'):
                need(s[k].playerGraphics == pack, 'pack not set')
            need(s['surf'].avatarFlags & 8, 'not surfing (avatar flags %#x)' % s['surf'].avatarFlags)
            need(s['end'].frame > s['surf'].frame, 'game froze')
        t('player_pack_%02d' % pack, dict(HM_SETUP, map=surf_map, pos=(5, 5), find=('shore',),
                                          settings={'fullHMCompat': 1, 'playerGraphics': pack}, flags=['FLAG_SYS_B_DASH'], vars=REPEL),
          ['@boot'] + field_after_boot() + walk('D', 3) + ['@shot pk%02d_walk' % pack, '@probe walk'] + ['press BD 16', 'wait 1', '@shot pk%02d_run' % pack]
          + ['wait 20'] + walk('U', 56) + surf_attempt() * 2 + ['@field 600'] + walk('U', 20)
          + ['@shot pk%02d_surf' % pack, '@probe surf', 'wait 60', '@probe end'], c_pack)
    return T
