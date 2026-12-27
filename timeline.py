"""校验镜头边界，按锚点生成整帧取样表。Python 3.9+，只依赖标准库。"""
import argparse
import csv
from fractions import Fraction
from pathlib import Path


def nearest(x):
    return (2*x.numerator + x.denominator) // (2*x.denominator)


def parse(r):
    if None in r:
        raise ValueError('多余列，多个锚点请用空格分隔')
    name = r['shot'].strip()
    a, b, n = (int(r[k]) for k in ('start', 'end', 'source_frames'))
    if not name or a < 0 or b <= a or n <= 0:
        raise ValueError('镜号为空或范围无效')
    if b-a == 1 and n != 1:
        raise ValueError('单帧镜头请先选出唯一源帧')
    # F 为成片绝对帧，K 为本段从零计数的源帧。两端自动包含。
    points = {a: 0, b-1: n-1}
    for pair in (r.get('anchors') or '').split():
        f, k = map(int, pair.split(':'))
        if not (a <= f < b and 0 <= k < n):
            raise ValueError('锚点越界 ' + pair)
        if f in points and points[f] != k:
            raise ValueError('锚点冲突 ' + pair)
        points[f] = k
    pairs = sorted(points.items())
    if any(p[1] > q[1] for p, q in zip(pairs, pairs[1:])):
        raise ValueError('源帧次序倒退')
    return name, a, b, pairs


def plan(rows, fps, hz):
    if fps <= 0 or hz <= 0:
        raise ValueError('帧率和采样率必须为正')
    def sample(f):
        return nearest(Fraction(f * hz, 1) / fps)
    result, seen, last = [], set(), None
    for line, r in enumerate(rows, 2):
        try:
            name, a, b, pts = parse(r)
            if name in seen:
                raise ValueError('镜段名称重复，请给分段加字母')
            if last is not None and a != last:
                raise ValueError('前一段出点和本段入点不同')
            seen.add(name)
            last = b
            j = 0
            prev = None
            for f in range(a, b):
                while j+1 < len(pts) and pts[j+1][0] <= f:
                    j += 1
                x, k = pts[j]
                if f > x:
                    y, target = pts[j+1]
                    k += nearest(Fraction((target-k)*(f-x), y-x))
                delta = '' if prev is None else k-prev
                result.append((name, f, k, int(x == f), delta, sample(f), sample(f+1)))
                prev = k
        except (ValueError, KeyError, TypeError, AttributeError) as err:
            raise ValueError(f'CSV 第 {line} 行有误，{err}') from err
    if not result:
        raise ValueError('空表')
    return result


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument('shots', type=Path)
    cmd.add_argument('--fps', default='30', help='成片帧率，如 30 或 24000/1001')
    cmd.add_argument('--hz', type=int, default=44100, help='每声道每秒采样数')
    cmd.add_argument('--out', type=Path, help='新 CSV 路径；缺省时只检查')
    args = cmd.parse_args()
    try:
        with args.shots.open(encoding='utf-8-sig', newline='') as fp:
            reader = csv.DictReader(fp)
            fields = reader.fieldnames or []
            required = {'shot', 'start', 'end', 'source_frames'}
            if len(fields) != len(set(fields)) or set(fields) not in [required, required | {'anchors'}]:
                raise ValueError('表头须为 shot,start,end,source_frames 和可选 anchors')
            rows = plan(reader, Fraction(args.fps), args.hz)
        if args.out:
            with args.out.open('x', encoding='utf-8-sig', newline='') as fp:
                writer = csv.writer(fp)
                writer.writerow(['shot','F','K','anchor','delta_K','audio_in','audio_out_excl'])
                writer.writerows(rows)
    except (ValueError, ZeroDivisionError, OSError) as err:
        cmd.error(str(err))
    print(f'F{rows[0][1]}–F{rows[-1][1]}，共 {len(rows)} 帧，'
          f'每声道 {rows[-1][-1]-rows[0][-2]} 个采样。')
    print('重复取帧次数', sum(r[4] == 0 for r in rows), '最大源帧步长',
          max((r[4] or 0 for r in rows), default=0))


if __name__ == '__main__':
    main()
