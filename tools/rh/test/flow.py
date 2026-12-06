#!/usr/bin/env python3
# Feature flow tests: drives the debug "flow" ROM (built with tools/rh/test/flow_rh_test.h) through the headless
# harness. Each test pokes a scenario into gRhFlowCfg before New Game (map, party, items, options...), plays a key
# script and checks gRhFlowProbe snapshots (screen callbacks, map, party, items, flags, vars...).
# Usage (WSL, from the repo root): python3 tools/rh/test/flow.py firered|emerald [test-name-substring ...]
import os, re, struct, subprocess, sys
sys.setrecursionlimit(50000)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
OUT = os.path.join(ROOT, 'build', 'flow')
ROM = os.path.join(OUT, 'flow.gba')
ELF = os.path.join(OUT, 'flow.elf')
HARNESS = os.path.join(ROOT, 'build', 'harness')
GAME = sys.argv[1] if len(sys.argv) > 1 else 'emerald'
FRLG = GAME == 'firered'

# ---------------------------------------------------------------- constants from the headers
def _read(p):
    with open(os.path.join(ROOT, p), encoding='utf-8', errors='replace') as f:
        return f.read()

def _game_branches(text):
    """drop the other game's side of '#if IS_FRLG' / '#else' blocks (other conditions keep both sides)"""
    out, stack = [], []          # stack entries: None (unknown condition) or True/False (this side is kept)
    for ln in text.split('\n'):
        st = ln.strip()
        if st.startswith('#if'):
            cond = st[3:].replace('def', '', 1) if st.startswith('#ifdef') else st[3:]
            if 'FRLG' in cond and '&&' not in cond and '||' not in cond:
                neg = '!' in cond or '== 0' in cond or 'FALSE' in cond
                stack.append(FRLG != neg)
            else:
                stack.append(None)
            continue
        if st.startswith('#else') and stack:
            if stack[-1] is not None:
                stack[-1] = not stack[-1]
            continue
        if st.startswith('#endif') and stack:
            stack.pop()
            continue
        if all(s is not False for s in stack):
            out.append(ln)
    return '\n'.join(out)

def _enum_consts(text, prefix):
    out = {}
    for m in re.finditer(r'^\s*(%s\w+)\s*=\s*([^,\n]+),' % prefix, text, re.M):
        out[m.group(1)] = m.group(2).strip()
    for m in re.finditer(r'^#define\s+(%s\w+)\s+(.+?)\s*(//.*)?$' % prefix, text, re.M):
        out.setdefault(m.group(1), m.group(2).strip())
    # auto-numbered enum members: NAME = previous + 1
    for blk in re.finditer(r'\benum\b[^{;]*\{(.*?)\}', text, re.S):
        body = re.sub(r'/\*.*?\*/', '', blk.group(1), flags=re.S)
        body = chr(10).join(l.split('//')[0] for l in body.splitlines() if not l.strip().startswith('#'))
        prev = None
        for ent in body.split(','):
            ent = ent.strip()
            m = re.match(r'^([A-Z]\w*)\s*(?:=\s*(.+))?$', ent, re.S)
            if not m:
                continue
            val = m.group(2).strip() if m.group(2) else ('(%s)+1' % prev if prev else '0')
            out.setdefault(m.group(1), val)
            prev = m.group(1)
    return out

class Consts:
    def __init__(self):
        self.raw = {}
        import glob
        files = sorted(glob.glob(os.path.join(ROOT, 'include', 'constants', '*.h'))) +             sorted(glob.glob(os.path.join(ROOT, 'include', 'config', '*.h')))
        # the game's own variant (..._frlg.h) wins for FireRed; other files keep the first definition
        files.sort(key=lambda f: (f.endswith('_frlg.h') == FRLG))
        for f in files:
            with open(f, encoding='utf-8', errors='replace') as fh:
                t = _game_branches(fh.read())
            for k, v in _enum_consts(t, r'(?:[A-Z])').items():
                if (f.endswith('_frlg.h') and FRLG) or k not in self.raw:
                    self.raw[k] = v
        self.cache = {}

    def __getitem__(self, name):
        if name in self.cache:
            return self.cache[name]
        expr = self.raw[name]
        expr = re.sub(r'//.*', '', expr)
        expr = re.sub(r'/\*.*?\*/', '', expr)
        expr = re.sub(r'\b([A-Z][A-Za-z0-9_]+)\b', lambda m: str(self[m.group(1)]) if m.group(1) in self.raw else m.group(1), expr)
        expr = re.sub(r'\b(0x[0-9a-fA-F]+|\d+)[uU][lL]?\b', r'\1', expr).replace('TRUE', '1').replace('FALSE', '0')
        val = int(eval(expr))
        self.cache[name] = val
        return val

C = Consts()

def mapid(name):
    v = C[name]
    return v >> 8, v & 0xFF

# ---------------------------------------------------------------- RhSettings field offsets (natural alignment)
def settings_offsets():
    t = _read('include/rh_settings.h')
    defs = {k: v for k, v in re.findall(r'^#define\s+(\w+)\s+([^\n/]+)', t, re.M)}
    body = re.search(r'struct RhSettings\s*\{(.*?)\n\};', t, re.S).group(1)
    body = re.sub(r'//[^\n]*', '', body)
    sizes = {'u8': 1, 's8': 1, 'bool8': 1, 'u16': 2, 's16': 2, 'u32': 4, 's32': 4}
    off, offs = 0, {}
    for decl in body.split(';'):
        decl = decl.strip()
        if not decl:
            continue
        m = re.match(r'(u8|s8|bool8|u16|s16|u32|s32)\s+(.*)', decl, re.S)
        if not m:
            raise ValueError('rh_settings.h: cannot parse ' + decl)
        sz = sizes[m.group(1)]
        for item in m.group(2).split(','):
            item = item.strip()
            am = re.match(r'(\w+)\s*(\[(.+)\])?', item)
            n = 1
            if am.group(3):
                e = am.group(3)
                for k, v in defs.items():
                    e = re.sub(r'\b%s\b' % k, '(%s)' % v.strip(), e)
                n = int(eval(e))
            off = (off + sz - 1) // sz * sz
            offs[am.group(1)] = (off, sz)
            off += sz * n
    return offs

SETTINGS = settings_offsets()

# ---------------------------------------------------------------- ELF symbols
SYMS, ADDR2SYM = {}, {}
for line in subprocess.run(['arm-none-eabi-nm', ELF], capture_output=True, text=True).stdout.splitlines():
    parts = line.split()
    if len(parts) == 3:
        a = int(parts[0], 16)
        SYMS[parts[2]] = a
        if parts[1] in 'tT':
            ADDR2SYM[a] = parts[2]
            ADDR2SYM[a | 1] = parts[2]

def cbname(a):
    return ADDR2SYM.get(a, '0x%08x' % a)

# ---------------------------------------------------------------- scenario (struct RhFlowCfg in rh_flowtest.c)
MAGIC = 0x574F4C46

def pack_cfg(sc):
    mg, mn = (0xFFFF, 0xFFFF)
    if 'map' in sc:
        mg, mn = mapid(sc['map'])
    x, y = sc.get('pos', (0, 0))
    party = sc.get('party', [])
    b = bytearray(352)
    struct.pack_into('<IHHhhBBBB', b, 0, MAGIC, mg, mn, x, y, sc.get('badges', 0), sc.get('gender', 0),
                     1 if sc.get('rerunNewGame') else 0, len(party))
    for i, p in enumerate(party):
        sp, lv = p[0], p[1]
        opt = p[2] if len(p) > 2 else {}
        struct.pack_into('<H', b, 16 + 2 * i, C[sp])
        b[28 + i] = lv
        b[34 + i] = opt.get('hp', 0)
        struct.pack_into('<H', b, 40 + 2 * i, C[opt['item']] if 'item' in opt else 0)
        for j, mv in enumerate(opt.get('moves', [])):
            struct.pack_into('<H', b, 52 + 8 * i + 2 * j, C[mv])
    for i, it in enumerate(sc.get('items', [])):
        name, q = (it, 1) if isinstance(it, str) else it
        struct.pack_into('<HH', b, 100 + 2 * i, C[name], 0)
        struct.pack_into('<H', b, 124 + 2 * i, q)
    sets = dict(sc.get('settings', {}))
    for i in range(24):
        struct.pack_into('<H', b, 148 + 2 * i, 0xFFFF)
    for i, (k, v) in enumerate(sets.items()):
        o, sz = SETTINGS[k]
        struct.pack_into('<HH', b, 148 + 2 * i, o, 0)
        struct.pack_into('<H', b, 196 + 2 * i, v)
    for i, f in enumerate(sc.get('flags', [])):
        struct.pack_into('<H', b, 244 + 2 * i, C[f])
    for i, (k, v) in enumerate(sc.get('vars', {}).items()):
        struct.pack_into('<H', b, 260 + 2 * i, C[k])
        struct.pack_into('<H', b, 272 + 2 * i, v)
    struct.pack_into('<I', b, 284, sc.get('money', 900000))
    for i, it in enumerate(sc.get('probeItems', [])):
        struct.pack_into('<H', b, 288 + 2 * i, C[it])
    for i, f in enumerate(sc.get('probeFlags', [])):
        struct.pack_into('<H', b, 304 + 2 * i, C[f])
    for i, v in enumerate(sc.get('probeVars', [])):
        struct.pack_into('<H', b, 336 + 2 * i, C[v])
    kinds = {'shore': 1, 'below': 2, 'grass': 3, 'floor': 4}
    if 'find' in sc:
        k = sc['find']
        struct.pack_into('<HH', b, 348, kinds[k[0]], C[k[1]] if len(k) > 1 else 0)
    return bytes(b)

PROBE_LEN = 132

class Snap(dict):
    __getattr__ = dict.__getitem__

def parse_probe(h, sc):
    b = bytes.fromhex(h)
    s = Snap()
    (s['frame'], cb1, cb2, s['mapGroup'], s['mapNum'], s['x'], s['y'], s['avatarFlags'], s['facing'], s['inBattle'],
     s['battleOutcome'], s['graphicsId'], s['partyCount']) = struct.unpack_from('<IIIHHhhBBBBHH', b, 0)
    s['cb1'], s['cb2'] = cbname(cb1), cbname(cb2)
    s['species'] = list(struct.unpack_from('<6H', b, 28))
    s['level'] = list(b[40:46])
    s['hp'] = list(struct.unpack_from('<6H', b, 46))
    s['maxHp'] = list(struct.unpack_from('<6H', b, 58))
    s['money'], s['badges'], flagBits = struct.unpack_from('<IHH', b, 72)
    counts = struct.unpack_from('<8H', b, 80)
    s['items'] = {it: counts[i] for i, it in enumerate(sc.get('probeItems', []))}
    s['flags'] = {f: bool(flagBits >> i & 1) for i, f in enumerate(sc.get('probeFlags', []))}
    vals = struct.unpack_from('<6H', b, 96)
    s['vars'] = {v: vals[i] for i, v in enumerate(sc.get('probeVars', []))}
    s['settingsHash'], s['enemySpecies'], s['flashLevel'] = struct.unpack_from('<IHH', b, 108)
    s['uiTheme'], s['playerGraphics'], s['saveStatus'], s['gender'] = b[116], b[117], b[118], b[119]
    s['seed'], s['controlsLocked'], s['frontObjGfx'], s['moneyMult'] = struct.unpack_from('<IIHB', b, 120)
    s['map'] = (s['mapGroup'], s['mapNum'])
    return s

# ---------------------------------------------------------------- running a test
BOOT = ['wait 10', '@cfg', 'wait 290', 'press A 4', 'wait 300', 'press A 4', 'wait 400', 'wait 400', 'press s 10',
        '@until_cb CB2_Overworld 3000', '@field 2400', 'wait 90']

def expand(lines, sc, shots):
    out = []
    probe = SYMS['gRhFlowProbe']
    for ln in lines:
        if ln == '@boot':
            out += expand(BOOT, sc, shots)
        elif ln == '@cfg':
            data = pack_cfg(sc)
            for i in range(0, len(data), 200):
                out.append('pokes %x %s' % (SYMS['gRhFlowCfg'] + i, data[i:i + 200].hex()))
        elif ln.startswith('@probe'):
            out += ['echo probe %s' % ln.split()[1], 'hex %x %d' % (probe, PROBE_LEN)]
        elif ln.startswith('@shot'):
            f = os.path.join(OUT, 'shots', ln.split()[1] + '.png')
            shots.append(f)
            out.append('shot ' + os.path.relpath(f, OUT))
        elif ln.startswith('@until_cb') or ln.startswith('@until_not_cb'):
            _, name, mx = ln.split()
            cmd = 'until' if ln.startswith('@until_cb') else 'untilne'
            out += ['echo wait %s' % ln[1:], '%s %x %x %s' % (cmd, probe + 8, SYMS[name] | 1, mx)]
        elif ln.startswith('@field'):        # back in the field with free controls
            mx = ln.split()[1] if len(ln.split()) > 1 else '600'
            out += ['echo wait field', 'until %x %x %s' % (probe + 8, SYMS['CB2_Overworld'] | 1, mx),
                    'until %x 0 %s' % (probe + 124, mx), 'wait 10']
        else:
            out.append(ln)
    return out

def run(test, verbose=False):
    sc = test['scenario']
    shots = []
    lines = expand(test['script'], sc, shots)
    if os.environ.get('TRACE'):     # TRACE=1: a screenshot after every key press after boot -> build/flow/trace/
        td = os.path.join(OUT, 'trace', test['name'])
        os.makedirs(td, exist_ok=True)
        for f in os.listdir(td):
            os.remove(os.path.join(td, f))
        tl, n, booted = [], 0, False
        for ln in lines:
            tl.append(ln)
            if ln.startswith('echo wait field'):
                booted = True
            if booted and (ln.startswith('press') or ln.startswith('until')):
                n += 1
                tl.append('shot %s' % os.path.join('trace', test['name'], '%03d_%s.png' % (n, ln.split()[0] + ln.split()[1])))
        lines = tl
    os.makedirs(os.path.join(OUT, 'shots'), exist_ok=True)
    sf = os.path.join(OUT, 'script_%s.txt' % test['name'])
    with open(sf, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    args = [HARNESS, ROM, sf]
    if test.get('save'):
        sav = os.path.join(OUT, test['save'])
        if test.get('freshSave') and os.path.exists(sav):
            os.remove(sav)
        args.append(sav)
    r = subprocess.run(args, capture_output=True, text=True, timeout=600, cwd=OUT)
    snaps, label, waits = {}, None, []
    for line in r.stdout.splitlines():
        if line.startswith('probe '):
            label = line.split()[1]
        elif line.startswith('hex ') and label:
            snaps[label] = parse_probe(line.split()[2], sc)
            label = None
        elif line.startswith('wait '):
            waits.append(line[5:])
        elif line.startswith('until '):
            if 'timeout' in line:
                return False, 'timeout waiting for ' + (waits[-1] if waits else '?'), snaps
    try:
        res = test['check'](snaps)
    except Exception as e:      # a missing snapshot etc.
        return False, 'check error: %r' % e, snaps
    if res is True or res is None:
        return True, '', snaps
    return False, str(res), snaps

def main():
    sys.path.insert(0, os.path.dirname(__file__))
    import flow_tests
    tests = flow_tests.tests(FRLG, C)
    want = sys.argv[2:]
    if want:
        tests = [t for t in tests if any(w in t['name'] for w in want)]
    fails = 0
    for t in tests:
        ok, why, snaps = run(t)
        print('%s %-28s %s' % ('PASS' if ok else 'FAIL', t['name'], why), flush=True)
        if not ok:
            fails += 1
            for k, s in snaps.items():
                print('   %-10s cb2=%s map=%s pos=(%d,%d) party=%s lv=%s hp=%s/%s items=%s flags=%s vars=%s money=%d theme=%d'
                      % (k, s.cb2, s.map, s.x, s.y, s.species[:s.partyCount], s.level[:s.partyCount],
                         s.hp[:s.partyCount], s.maxHp[:s.partyCount], s['items'], s['flags'], s['vars'], s.money,
                         s.uiTheme))
    print('TOTAL %d tests, %d FAILED' % (len(tests), fails))

if __name__ == '__main__':
    main()
