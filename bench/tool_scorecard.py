"""Render a local CLI benchmark report as a self-contained HTML scorecard."""
import argparse
from base64 import b64encode
from html import escape
import json
from math import isfinite
from pathlib import Path
from statistics import median


STYLE = """
:root {
  color-scheme: dark;
  --page: #101011; --ink: #faf7f1; --quiet: #aba9a6; --rule: #323234;
  --fire: #ff9148; --blood: #ff6586;
  --mono: ui-monospace, 'SFMono-Regular', Menlo, Consolas, monospace;
}
* {box-sizing: border-box}
body {margin: 0; background: var(--page); color: var(--ink);
  font: 16px/1.45 system-ui, sans-serif; font-variant-numeric: tabular-nums}
main {max-width: 1160px; margin: auto; padding: 30px clamp(16px,4vw,48px) 42px}
.mast, .summary, .caption {display: flex; align-items: center; justify-content: space-between;
  flex-wrap: wrap; gap: 8px 18px}
.mast, .caption p, .meta, thead, .mobile {font: 13px/1.5 var(--mono); color: var(--quiet)}
.mast {border-bottom: 1px solid var(--rule); padding-bottom: 18px}
.brand {display: flex; align-items: center; gap: 10px; color: var(--ink)}
.brand img {width: 24px; height: 27px}
.summary {margin: 24px 0 32px}
h1 {display: flex; align-items: center; gap: .27em; margin: 0;
  font-size: clamp(29px,6vw,68px); letter-spacing: -.055em; line-height: 1.1}
h1 i {width: .5em; height: 2px; background: var(--quiet)}
.fire {color: var(--fire)} .blood {color: var(--blood)}
p {margin: 0}
.summary p {font-size: 15px; color: var(--quiet)}
.summary strong {display: block; color: var(--ink); font-weight: 550}
section + section {margin-top: 36px}
h2 {font-size: 20px; letter-spacing: -.035em; margin: 0}
.caption {margin-bottom: 10px}
table {border-collapse: collapse; width: 100%; table-layout: fixed}
tr {border-bottom: 1px solid var(--rule)}
td, th {padding: 12px 6px; text-align: right; overflow-wrap: anywhere}
th {font-weight: 500; text-align: left; padding-left: 0}
thead {border-top: 1px solid var(--rule)}
thead th {text-align: right; padding: 8px 6px}
thead th:first-child {width: 24%; text-align: left; padding-left: 0}
thead th:nth-child(4) {width: 22%; text-align: left; padding-left: 22px}
thead th:last-child {width: 16%}
td:last-child, th:last-child {padding-right: 0}
td {font: 15px/1.45 var(--mono)}
td small, th small {display: block; font: 12px/1.45 var(--mono); color: var(--quiet)}
td small {margin-bottom: 2px}
th small {margin-top: 5px}
.winner {font-weight: bold}
.bars {padding-left: 22px}
.track {display: block; background: repeating-linear-gradient(135deg,#252527 0 2px,transparent 2px 6px);
  height: 10px; outline: 1px solid var(--rule)}
.track + .track {margin-top: 6px}
.track i {display: block; height: 100%; background: currentColor}
@media screen and (prefers-reduced-motion: no-preference) {
  .track i {transform-origin: left; animation: grow .7s cubic-bezier(.2,.65,.25,1) both}
  @keyframes grow {from {transform: scaleX(0)} to {transform: scaleX(1)}}
}
.context {font-size: 14px; color: #c2bfbd; margin: -12px 0 24px}\nfooter {margin-top: 28px; color: var(--quiet); font-size: 14px}
footer p + p {margin-top: 10px}
.meta {overflow-wrap: anywhere}
.mobile {display: none}
@media (max-width: 800px) {
  main {padding-top: 18px}
  .mast {font-size: 12px}
  .summary {margin: 18px 0 24px}
  .summary p {font-size: 14px}
  .caption {display: block}
  .caption p {margin-top: 3px; font-size: 12px}
  table, tbody {display: block}
  thead {position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%)}
  tbody {border-top: 1px solid var(--rule)}
  tr {display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); align-items: center;
    gap: 10px 6px; padding: 16px 0}
  th, td, .bars {padding: 0; text-align: left}
  th {grid-column: 1 / 3}
  td {font-size: 14px}
  .bars {grid-area: 2 / 1 / 3 / -1}
  .winner {grid-area: 1 / 3; text-align: right}
  .mobile {display: block; font-size: 11px}
  .track {height: 7px}
  .track + .track {margin-top: 4px}
}
@media print {
  :root {color-scheme: light; --page: white; --ink: black; --quiet: #555;
    --fire: #ab4700; --blood: #b51c44; --rule: #ccc}
  .track i {print-color-adjust: exact; -webkit-print-color-adjust: exact}
  tr {break-inside: avoid}
}
"""


def measure(case, role, rounds):
    values = case['samples_ms'][role]
    if len(values) != rounds or not all(isfinite(v) and v > 0 for v in values):
        raise ValueError(f"{case['name']} needs {rounds} positive finite {role} samples")
    return median(values)


def row(case, rounds, before=None, repeat=None):
    fire, blood, reference = (measure(case, role, rounds) for role in ('fire', 'blood', 'reference'))
    slower = max(fire, blood)
    ratio = slower / min(fire, blood)
    winner = 'Fire' if fire < blood else 'Blood' if blood < fire else 'Tie'
    factor = '1.00×' if fire == blood else ('&lt;1.01×' if ratio < 1.005 else f'{ratio:.2f}×')
    places = 3 if fire == blood or f'{fire:.3f}' != f'{blood:.3f}' else 6

    def timing(role, elapsed):
        detail = ''
        if role == 'fire' and before is not None:
            detail = f'<small>Was {before:.3f}</small>'
        if role == 'blood' and repeat is not None:
            detail = f'<small>Check {repeat[1]:.3f}</small>'
        if role == 'fire' and repeat is not None:
            detail += f'<small>Check {repeat[0]:.3f}</small>'
        return (f'<td class="{role}"><span class="mobile">{role.capitalize()}</span>'
                f'<small>{escape(case[role])}</small>{elapsed:.{places}f}{detail}</td>')

    def bar(role, elapsed):
        return (f'<span class="track {role}">'
                f'<i style="width:{100 * elapsed / slower:.3f}%"></i></span>')

    paired = zip(case['samples_ms']['fire'], case['samples_ms']['blood'])
    wins = sum((a < b if winner == 'Fire' else b < a) for a, b in paired)
    tally = f'<small>{wins}/{rounds} runs</small>' if winner != 'Tie' else ''
    note = f'<small>{escape(case["note"])}</small>' if case.get('note') else ''
    return winner, f"""
      <tr>
        <th scope="row">{escape(case['name'])}{note}</th>
        {timing('fire', fire)}
        {timing('blood', blood)}
        <td class="bars" aria-hidden="true">{bar('fire', fire)}{bar('blood', blood)}</td>
        <td class="winner {winner.lower()}"><small>{winner}</small>{factor}{tally}</td>
        {timing('reference', reference)}
      </tr>"""


def section(title, description, rows):
    return f"""
    <section>
      <div class="caption"><h2>{title}</h2><p>{description}</p></div>
      <table aria-label="{title}, median times in milliseconds">
        <thead><tr>
          <th scope="col">Workload</th>
          <th scope="col" class="fire">Fire</th>
          <th scope="col" class="blood">Blood</th>
          <th scope="col">Time ↓</th>
          <th scope="col">Winner</th>
          <th scope="col">Reference</th>
        </tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
    </section>"""


def aligned(report, other):
    if other is None:
        return
    for field in ('chip', 'os', 'versions', 'fixture_sha256', 'archive_sha256'):
        if report[field] != other[field]:
            raise ValueError(f'Cannot compare reports with different {field}')
    if len(report['cases']) != len(other['cases']):
        raise ValueError('Different workload counts')
    for a, b in zip(report['cases'], other['cases']):
        for key in ('group', 'name', 'commands', 'expected_sha256', 'normalize'):
            if a[key] != b[key]:
                raise ValueError(f'Workloads differ on {key}')


def render(report, before=None, repeat=None):
    aligned(report, before)
    aligned(report, repeat)
    if repeat and report['binary_sha256'] != repeat['binary_sha256']:
        raise ValueError('Repeat must use identical binaries')
    rounds, warmups = report['rounds'], report['warmups']
    if not isinstance(rounds, int) or rounds < 1 or not isinstance(warmups, int) or warmups < 0:
        raise ValueError('Expected positive rounds and nonnegative warmups')
    groups = {'Fire': [], 'Extra': []}
    winners = []
    confirmed = 0
    for i, case in enumerate(report['cases']):
        old = measure(before['cases'][i], 'fire', before['rounds']) if before else None
        check = [measure(repeat['cases'][i], k, repeat['rounds']) for k in ('fire', 'blood')] if repeat else None
        if check and check[0] < check[1]:
            confirmed += 1
        winner, markup = row(case, rounds, old, check)
        groups[case['group']].append(markup)
        if case['group'] == 'Fire':
            winners.append(winner)
    if len(winners) != 5:
        raise ValueError('Expected exactly five Fire workloads for the headline score')
    ties = winners.count('Tie')
    tied = f" · {ties} tied" if ties else ''
    details = []
    if before:
        details.append('“Was” gives the median for the original Fire tools on the same inputs.')
    if repeat:
        details.append(f'“Check” uses blocking waits over {repeat["rounds"]} more runs with the same binaries. '
                       f'Fire had a lower median than Blood on {confirmed} of {len(report["cases"])} workloads in that check.')
    context = '<p class="context">' + ' '.join(details) + '</p>' if details else ''
    primary = section('Fire workloads', 'Median time in ms · Shorter bars win', groups['Fire'])
    extra = section('Extra workloads', 'Median time in ms · Excluded from score',
                    groups['Extra']) if groups['Extra'] else ''
    versions = ' · '.join(escape(str(v)) if k in ('fd', 'jq', 'awk', 'rg')
                          else f'{escape(k)} {escape(str(v))}' for k, v in report['versions'].items())
    date = f" · {escape(report['utc'][:10])} UTC" if report.get('utc') else ''
    icon = Path(__file__).resolve().parents[1] / 'web/app/icon.svg'
    logo = ''
    if icon.is_file():
        data = b64encode(icon.read_bytes()).decode('ascii')
        logo = f'<img alt="" src="data:image/svg+xml;base64,{data}">'
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Fire vs Blood · CLI benchmarks</title>
  <style>{STYLE}</style>
</head>
<body>
  <main>
    <header class="mast"><span class="brand">{logo}Fire / CLI benchmarks</span>
      <span>{escape(report['chip'])} · {escape(report['os'])}{date}</span></header>
    <div class="summary">
      <h1><span class="fire">Fire</span> {winners.count('Fire')} <i></i>
        {winners.count('Blood')} <span class="blood">Blood</span></h1>
      <p><strong>Wins across 5 Fire workloads{tied}</strong>
        {rounds} measured runs · {warmups} warmups per tool</p>
    </div>
    {context}\n{primary}
{extra}
    <footer>
      <p>Each row compares Fire (top bar) with Blood (bottom bar).
      The longer bar fills the row. The multiplier divides the slower median by the faster one.
      The count shows how often the median winner finished first in paired runs.
      Reference tools are outside the score.</p>
      <p>All inputs were generated on one machine. The five scored cases come from Fire’s existing
      utility suite. The extra cases use local data and the commands shared by both tools.
      Timings include process startup and output capture. All six run orders were balanced.
      Every result was checked after timing. The results apply only to these workloads and tool versions.</p>
      <p class="meta">{versions}</p>
    </footer>
  </main>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--before', type=Path, help='Prior run on the same inputs.')
    parser.add_argument('--blocking', type=Path, help='Independent rerun with blocking waits.')
    args = parser.parse_args()
    if any(f and f.resolve() == args.output.resolve() for f in (args.report, args.before, args.blocking)):
        parser.error('Choose a different output path to preserve the report')
    try:
        def load(path):
            return json.loads(path.read_text(encoding='utf-8')) if path else None
        html = render(load(args.report), load(args.before), load(args.blocking))
        args.output.write_text(html, encoding='utf-8')
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
