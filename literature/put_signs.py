#!/usr/bin/env python3
"""
put_signs.py -- put the caste signs found by caste_signs.py into the page texts: "19, 14, 9%" back to "1(queen), 1(male), 9(worker)".

caste_signs.py gives the place of each sign on the image and Tesseract's words with their places. The sign's place gives
the character(s) Tesseract read there; that reading is laid beside the library text (alignment, letter by letter), and
the same characters are replaced there. A sign is placed only when the text around it agrees (6 of 10 letters in 12 on
each side) and it is not inside a word. A sign less certain than 0.9995 must also stand where Tesseract read one of the
characters it makes of signs, and never on a digit or on the Q. of a name (Q. ilex); below 0.998 it is dropped (between
0.97 and 0.998 8 of 21 were wrong, from 0.9995 on 0 of 80, 25 Dec 2026). No sign replaces a letter of a word or part
of a page number. (On Brian's Mac Terminal the recognizer adds many false finds with a
certainty below 0.99, letter pairs such as di; in the Linux shell it does not. The real ones agree, 205 of 205, 25 Dec 2026.)
What cannot be placed is counted in decisions.tsv and never guessed.

  python3 put_signs.py --library ~/antcat/literature --signs RUN --out SET      (needs edlib; writes a set for apply_page_texts.py)
"""
import argparse, collections, csv, os, re, sys

LIKELY = set('?$%©®§Ÿÿ¢@€£¥983Q&gOo0256SdJ¥#°*+')
FLOOR, SURE = .998, .9995        # below FLOOR a find is dropped; from SURE on it needs no support from the character read
ODD = set('?$%©®§Ÿÿ¢@€£¥983Q&2')     # what a less certain sign must stand on; never a plain letter
NARROW = set("ijl1.,;:'!|()[]ftrI")


def place(words, sign):
    """(first, last, sure) : character range of the reading that stands where the sign is; first == last: between words.
    words: (left, top, width, height, text, start of the word in the reading)"""
    _, x, y, w, h, sure = sign
    cx, cy = x + w / 2, y + h / 2
    row = [q for q in words if q[1] - .3 * h <= cy <= q[1] + q[3] + .3 * h]
    for left, top, width, height, text, at in row:
        if not left - 2 <= cx <= left + width + 2:
            continue
        unit = [.55 if c in NARROW else 1. for c in text]
        scale, pos, spans = width / sum(unit), left, []
        for u in unit:
            spans.append((pos, pos + u * scale))
            pos += u * scale
        inside = [i for i, (a, b) in enumerate(spans) if x - .15 * w <= (a + b) / 2 <= x + 1.15 * w]
        if not inside:
            inside = [min(range(len(spans)), key=lambda i: abs(sum(spans[i]) / 2 - cx))]
        good = [i for i in inside if text[i] in LIKELY]
        if len(good) != len(inside):        # one place aside is the usual error of the estimate
            near = [i for i in range(max(0, inside[0] - 1), min(len(text), inside[-1] + 2)) if text[i] in LIKELY]
            if good or near:
                inside = [min(good or near, key=lambda i: abs(sum(spans[i]) / 2 - cx))]
            else:
                inside = [i for i in inside if text[i] not in '.,;:()'] or inside
        inside = [i for i in inside if text[i] not in '.,;:()/'] or inside
        left_of, right_of, there = text[:inside[0]][-1:], text[inside[-1] + 1:][:1], ''.join(text[i] for i in inside)
        if sure < SURE and (not any(c in ODD for c in there) or left_of.isalnum() or right_of.isalnum()):
            return None                     # 28, &c.
        if there.isalpha() and (left_of.islower() or right_of.islower()) or left_of.islower() and right_of.islower():
            return None                     # part of a word
        if left_of.isdigit() and right_of.isdigit() and sure < 1:
            return None                     # inside a number: 1917
        return at + inside[0], at + inside[-1] + 1
    if sure < SURE:
        return None
    before = [q for q in row if q[0] + q[2] <= cx]
    if before:
        q = max(before, key=lambda q: q[0])
        if cx - q[0] - q[2] < 6 * h:
            return at_end(q), at_end(q)
    after = [q for q in row if q[0] >= cx]
    if after:
        q = min(after, key=lambda q: q[0])
        if q[0] - cx < 6 * h:
            return q[5], q[5]
    return None


def at_end(q):
    return q[5] + len(q[4])


def reading(rows):
    words, text = [], ''
    line = None
    for r in rows:
        if r['level'] != '5' or not (r['text'] or '').strip():
            continue
        key = (r['block_num'], r['par_num'], r['line_num'])
        text += '' if line is None else ' ' if key == line else '\n'
        line = key
        words.append((int(r['left']), int(r['top']), int(r['width']), int(r['height']), r['text'], len(text)))
        text += r['text']
    return words, text


def mapping(read, library):
    """for each character of the reading its place in the library text, and whether it is the same character"""
    import edlib
    flat = lambda t: re.sub(r'\s', ' ', t)
    known = set(sorted(set(flat(read)))[:250])          # edlib takes at most 256 different characters
    only = lambda t, other: ''.join(c if c in known else other for c in flat(t))
    path = edlib.align(only(read, '\x01'), only(library, '\x02'), mode='NW', task='path')['cigar'] or ''
    to, same, i, j = [0] * (len(read) + 1), [False] * (len(read) + 1), 0, 0
    for n, op in re.findall(r'(\d+)([=XID])', path):
        for _ in range(int(n)):
            if op in '=X':
                to[i], same[i] = j, op == '='
                i, j = i + 1, j + 1
            elif op == 'I':
                to[i], same[i] = j, False
                i += 1
            else:
                j += 1
    to[len(read)] = len(library)
    return to, same


def put(library, rows, signs):
    """(new text, placed, not placed)"""
    words, read = reading(rows)
    if not words:
        return library, 0, len(signs)
    to, same = mapping(read, library)
    edits, missed = {}, 0
    for sign in signs:
        spot = place(words, sign)
        if spot:
            a, b = spot
            around = [same[i] for i in list(range(max(0, a - 12), a)) + list(range(b, min(len(read), b + 12))) if not read[i].isspace()]
            if len(around) >= 5 and sum(around) >= .6 * len(around):
                la, lb = to[a], (to[b - 1] + 1 if b > a else to[a])
                if b > a and not any(c in LIKELY for c in library[la:lb]):      # one place aside: take the odd character next to it
                    near = [i for i in (la - 1, lb) if 0 <= i < len(library) and library[i] in ODD]
                    if near:
                        la, lb = near[0], near[0] + 1
                    elif library[la:lb].strip() in ('', '/') or library[la:lb] in '.,;:()':
                        missed += 1
                        continue
                if library[la:lb].isdigit() and library[la - 1:la].isdigit() and library[lb:lb + 1].isdigit():
                    missed += 1             # inside a number
                    continue
                if sign[5] < SURE and (any(c.isdigit() for c in library[la:lb]) or library[la:lb] == 'Q' and re.match(r'\.\s?[a-z]', library[lb:])) \
                        or in_word(library, la, lb):
                    missed += 1
                    continue
                if a == b and lb < len(library) and a > 0:
                    la = lb = to[a - 1] + 1
                    edits[la, lb] = ' ' + sign[0]
                elif not any(la < q[1] and q[0] < lb for q in edits):
                    edits[la, lb] = sign[0]
                else:
                    missed += 1
                continue
        missed += 1
    for (a, b), s in sorted(edits.items(), reverse=True):
        if library[a:b] != s:
            library = library[:a] + s + library[b:]
    return library, len(edits), missed


def in_word(library, a, b):
    """the characters a to b are part of a real word (d'histoire, AKTAC), or of a line that is only a number (a page number)"""
    there = library[a:b]
    if any(c.isalpha() for c in there):
        i, j = a, b
        while i and (library[i - 1].isalpha() or library[i - 1] in "'\u2019"):
            i -= 1
        while j < len(library) and (library[j].isalpha() or library[j] in "'\u2019"):
            j += 1
        if sum(c.isalpha() and c not in 'dgcfoOQSGYJ\u0178\u00ff' for c in library[i:a] + library[b:j]) >= 3:
            return True
    if there.isdigit():
        line = library[library.rfind('\n', 0, a) + 1:(library + '\n').find('\n', b)].strip()
        return line.isdigit() and len(line) > 1
    return False


def self_test():
    row = lambda text, left, width: dict(level='5', block_num='1', par_num='1', line_num='1', left=str(left), top='0', width=str(width),
                                         height='40', text=text)
    rows = [row('Buchara', 0, 140), row('19,', 160, 50), row('14,', 230, 50), row('9%,', 300, 50), row('19.VIII', 370, 140)]
    signs = [('\u2640', 180, 0, 20, 38, 1.0), ('\u2642', 250, 0, 20, 38, 1.0), ('\u263f', 320, 0, 20, 38, 1.0)]
    got = put('Buchara 19, 14, 9%, 19.VIII', rows, signs)
    assert got == ('Buchara 1\u2640, 1\u2642, 9\u263f, 19.VIII', 3, 0), got
    assert put('A page about something else entirely', rows, signs)[1] == 0      # no agreement, nothing placed
    assert in_word("Dictionnaire d'histoire", 13, 14) and in_word('AKTAC 1976', 4, 5) and in_word('x\n269\ny', 4, 5)
    assert not in_word('les dd zu', 5, 6) and not in_word('une 9.', 4, 5) and not in_word('du de Disco', 3, 4)
    print('self-test ok')


def main():
    if '--self-test' in sys.argv:
        return self_test()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for x in ('library', 'signs', 'out'):
        a.add_argument('--' + x, required=True)
    a.add_argument('--only', help='ref_id, page: only these pages')
    o = a.parse_args()
    lib = os.path.expanduser(o.library)
    only = {tuple(r[:2]) for r in csv.reader(open(o.only, encoding='utf-8'), delimiter='\t')} if o.only else None
    found = collections.defaultdict(list)
    for r in csv.reader(open(os.path.join(o.signs, 'signs.tsv'), encoding='utf-8'), delimiter='\t'):
        if len(r) == 8 and float(r[7]) >= FLOOR and (only is None or (r[0], r[1]) in only):
            found[r[0], r[1]].append((r[2], *map(int, r[3:7]), float(r[7])))
    os.makedirs(os.path.join(o.out, 'text'), exist_ok=True)
    versions, log = [], []
    for (ref, page), signs in found.items():
        path = os.path.join(lib, 'pages', ref, f'p{int(page):04d}.txt')
        tsv = os.path.join(o.signs, 'tsv', f'{ref}_p{page}.tsv')
        if not (os.path.exists(path) and os.path.exists(tsv)):
            log.append((ref, page, len(signs), 0, len(signs)))
            continue
        old = open(path, encoding='utf-8').read()
        with open(tsv, encoding='utf-8') as f:
            new, n, missed = put(old, csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE), signs)
        log.append((ref, page, len(signs), n, missed))
        if new != old:
            versions.append((ref, page, 'caste signs from the image', ''))
            with open(os.path.join(o.out, 'text', f'{ref}_p{page}.txt'), 'w', encoding='utf-8') as f:
                f.write(new)
    for name, head, rows in (('versions.tsv', ('ref_id', 'page', 'version', 'lang'), versions),
                             ('decisions.tsv', ('ref_id', 'page', 'signs', 'placed', 'not_placed'), log)):
        with open(os.path.join(o.out, name), 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f, delimiter='\t', lineterminator='\n')
            w.writerow(head)
            w.writerows(rows)
    print(len(log), 'pages with signs,', len(versions), 'changed,', sum(r[3] for r in log), 'signs placed,', sum(r[4] for r in log), 'not placed')


if __name__ == '__main__':
    csv.field_size_limit(sys.maxsize)
    main()
