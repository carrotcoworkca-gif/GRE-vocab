#!/usr/bin/env python3
"""Build the standalone review pages with the vocab data embedded: vocab-review.html (text) and voice.html (spoken).

Usage: python3 -I /mnt/project-files/web/build.py
Reads  /mnt/project-files/vocab/vocab-unit*.md, vocab-syn*.md and vocab-conf*.md
Writes /mnt/project-files/web/vocab-review.html (published as index.html), voice.html and words.bin
words.bin holds the words, AES-GCM encrypted: the site is public and the word files follow a copyrighted book.
The key is in /mnt/project-files/web/site-key.txt (never publish it). Open the site once with #k=<key> after the address.
voice.html takes its question logic from the core-marked parts of template.html
"""
import base64, datetime, glob, json, os, re, secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # pip install cryptography

ROOT = os.path.dirname(os.path.abspath(__file__))
VOCAB = os.path.join(os.path.dirname(ROOT), 'vocab')

COLS = {'單字': 'word', '詞性': 'pos', '中文釋義': 'def', '釋義': 'def', '字根字首': 'root',
        '書上例句': 'book', '自編例句': 'own', '錯過次數': 'miss', '新增日期': 'date', '單元': 'unit',
        '同義字': 'syn', '同義字（暫不考）': 'synx', '衍生詞': 'deriv', '中文釋義（自編）': 'def', '主字': 'head',
        'GRE 練習題原文': 'gre', 'GRE 練習題原文（其他）': 'gre2', '書上例句中譯': 'bookzh', '書上例句 2': 'book2',
        '字源拆解': 'ety', '衍生詞（書上）': 'derivx', '頁碼': 'page', '來源': 'from'}


def split_row(line):
    s = line.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|') and not s.endswith('\\|'):
        s = s[:-1]
    out, cur, i = [], '', 0
    while i < len(s):
        if s[i] == '\\' and i + 1 < len(s) and s[i + 1] == '|':
            cur += '|'; i += 2; continue
        if s[i] == '|':
            out.append(cur.strip()); cur = ''
        else:
            cur += s[i]
        i += 1
    out.append(cur.strip())
    return out


def key_of(w):
    k = re.sub(r'[^a-z0-9\-]+', '_', w.lower().strip())[:150]
    return k or '_'


def parse_file(path):
    name = os.path.basename(path)
    res, head = [], None
    for line in open(path, encoding='utf-8').read().splitlines():
        if not line.strip().startswith('|'):
            head = None; continue
        cells = split_row(line)
        if all(re.match(r'^:?-{2,}:?$', c) or c == '' for c in cells):
            continue
        if head is None:
            if '單字' in cells:
                head = [COLS.get(c) for c in cells]
            continue
        o = {}
        for i, k in enumerate(head):
            if k:
                v = re.sub(r'<br\s*/?>', ' ', cells[i] if i < len(cells) else '', flags=re.I).strip()
                if v:
                    o[k] = v
        if not o.get('word'):
            continue
        if o.get('gre2'):  # more sentences, separated by //
            o['gre2'] = [s.strip() for s in o['gre2'].split('//') if s.strip()]
        try:
            o['miss'] = int(o.get('miss', '0'))
        except ValueError:
            o['miss'] = 0
        if not o['miss']:
            del o['miss']
        if o.pop('from', '') == '電子版匯入':  # in the book, not studied yet
            o['imp'] = 1
        if name.lower().startswith('vocab-syn'):
            o['src'] = 'syn'
        res.append(o)
    return res


CONF_COLS = {'字 A': 'a', '字 B': 'b', '例句 A（自編）': 'exa', '例句 B（自編）': 'exb', '差異（自編）': 'diff'}


def parse_conf(path):
    """Confusable pairs: one row per pair, the blank marked with {braces} in each sentence."""
    res, head = [], None
    for line in open(path, encoding='utf-8').read().splitlines():
        if not line.strip().startswith('|'):
            head = None; continue
        cells = split_row(line)
        if head is None:
            if '字 A' in cells:
                head = [CONF_COLS.get(c) for c in cells]
            continue
        if all(re.match(r'^:?-{2,}:?$', c) for c in cells):
            continue
        o = {k: cells[i] for i, k in enumerate(head) if k and i < len(cells)}
        ok = o.get('a') and o.get('b') and all(re.match(r'^[^{}]*\{[^{}]+\}[^{}]*$', o.get(k, '')) for k in ('exa', 'exb'))
        if ok:
            res.append(o)
        else:
            print('WARNING: skipped bad row in', os.path.basename(path), ':', line)
    return res


def main():
    paths = sorted(glob.glob(os.path.join(VOCAB, 'vocab-syn*.md'))) + \
        sorted(glob.glob(os.path.join(VOCAB, 'vocab-unit*.md')))
    seen = {}
    for p in paths:
        for o in parse_file(p):
            seen[key_of(o['word'])] = o  # unit files override syn entries
    words = list(seen.values())
    confs = []
    for p in sorted(glob.glob(os.path.join(VOCAB, 'vocab-conf*.md'))):
        confs += parse_conf(p)
    for c in confs:
        for w in (c['a'], c['b']):
            if key_of(w) not in seen:
                print('WARNING: pair', c['a'], '/', c['b'], 'will not be asked,', w, 'is not in the word files')
    seed = json.load(open(os.path.join(ROOT, 'seed.json'), encoding='utf-8'))
    tpl = open(os.path.join(ROOT, 'template.html'), encoding='utf-8').read()
    data = {'words': words, 'confs': confs, 'built': datetime.date.today().isoformat(), 'files': len(paths), 'seed': seed}
    key = base64.urlsafe_b64decode(open(os.path.join(ROOT, 'site-key.txt')).read().strip() + '==')
    iv = secrets.token_bytes(12)
    blob = iv + AESGCM(key).encrypt(iv, json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), None)
    open(os.path.join(ROOT, 'words.bin'), 'wb').write(blob)
    unlock = open(os.path.join(ROOT, 'unlock.html'), encoding='utf-8').read().replace('__VER__', iv.hex()[:12])
    spk = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 5.5a9 9 0 0 1 0 13"/></svg>'
    out = tpl.replace('__SPK__', spk).replace('__UNLOCK__', unlock)
    dst = os.path.join(ROOT, 'vocab-review.html')
    open(dst, 'w', encoding='utf-8').write(out)
    core = re.findall(r'/\*<core>\*/\n(.*?)/\*</core>\*/', tpl, flags=re.S)
    voice = open(os.path.join(ROOT, 'template-voice.html'), encoding='utf-8').read()
    voice = voice.replace('/*__CORE__*/', '\n'.join(core)).replace('__UNLOCK__', unlock)
    open(os.path.join(ROOT, 'voice.html'), 'w', encoding='utf-8').write(voice)
    print('wrote', dst, 'voice.html and words.bin,', len(words), 'words from', len(paths), 'files,', len(confs), 'pairs')


if __name__ == '__main__':
    main()
