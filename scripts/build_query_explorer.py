"""Display every saved retrieval query with its own chance reference and denominator."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import html
import json
import math
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {'eligible', 'no_references_after_exclusions', 'no_positive_references_after_exclusions', 'zero_query_vector'}


def load_results(directory: Path) -> tuple[list[dict], dict]:
    loaded = {}
    fingerprints = {}
    for name in ('retrieval_queries.csv', 'split_manifest.csv'):
        path = directory / name
        fingerprints[name] = hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
        with path.open(encoding='utf-8-sig', newline='') as handle:
            loaded[name] = list(csv.DictReader(handle))
    assignments = {}
    for row in loaded['split_manifest.csv']:
        if row['group'] in assignments or row['split'] not in {'train', 'validation', 'test'}:
            raise ValueError('Duplicate identity or unsupported split')
        assignments[row['group']] = row
    tests = {key for key, row in assignments.items() if row['split'] == 'test'}
    training = Counter(row['moa'] for row in assignments.values() if row['split'] == 'train')
    seen = set()
    queries = []
    for raw in loaded['retrieval_queries.csv']:
        group = raw['group']
        if group in seen or group not in tests or raw['moa'] != assignments[group]['moa']:
            raise ValueError('Query identity or annotation does not match the test split')
        seen.add(group)
        n, m = int(raw['reference_count']), int(raw['positive_reference_count'])
        status = raw['status']
        if status not in STATUSES or not (0 <= m <= n <= sum(training.values())) or m > training[raw['moa']]:
            raise ValueError('Invalid reference counts or query status')
        row = dict(raw, reference_count=n, positive_reference_count=m)
        if status == 'eligible':
            if not 0 < m <= n or raw['top1_correct'] not in {'True', 'False'} or not raw['nearest_compound']:
                raise ValueError('Eligible query lacks support or top-1 outcome')
            for field in ('average_precision', 'random_ap_expectation', 'random_top1_expectation'):
                row[field] = float(raw[field])
                if not math.isfinite(row[field]) or not 0 <= row[field] <= 1:
                    raise ValueError('Retrieval probabilities must be finite and within [0, 1]')
            harmonic = sum(1 / i for i in range(1, n + 1))
            expected = 1.0 if n == 1 else harmonic / n + (m - 1) * (n - harmonic) / (n * (n - 1))
            if not math.isclose(row['random_ap_expectation'], expected, abs_tol=1e-12) or not math.isclose(row['random_top1_expectation'], m / n, abs_tol=1e-12):
                raise ValueError('Chance reference disagrees with its query denominator')
        else:
            if any(raw[field] for field in ('average_precision', 'random_ap_expectation', 'random_top1_expectation', 'top1_correct', 'nearest_compound')):
                raise ValueError('Ineligible queries must retain missing outcomes, not invented scores')
            if status == 'no_references_after_exclusions' and n != 0:
                raise ValueError('No-reference status contradicts its denominator')
            if status == 'no_positive_references_after_exclusions' and not (n > 0 and m == 0):
                raise ValueError('No-positive status contradicts its denominator')
            if status == 'zero_query_vector' and not (n >= m > 0):
                raise ValueError('Zero-vector status contradicts its denominator')
        queries.append(row)
    if not tests or seen != tests:
        raise ValueError('Every test identity must be represented exactly once')
    return queries, fingerprints


def page(fragment, caption, fingerprints, *, title, question, finding, table_title, help_text, headers, records):
    """Embed an accessible table and a self-contained chart in the offline page."""
    escape = html.escape
    columns = ''.join(f'<th scope="col" role="columnheader">{escape(label)}</th>' for label in headers)
    rows = []
    for record in records:
        if len(record) != len(headers):
            raise ValueError('Every displayed value needs a column label')
        cells = [f'<th scope="row" role="rowheader">{escape(str(record[0]))}</th>']
        for label, value in zip(headers[1:], record[1:]):
            cells.append(f'<td role="cell"><span class="label" aria-hidden="true">{escape(label)}</span>'
                         f'<span>{escape(str(value))}</span></td>')
        rows.append('          <tr role="row">' + ''.join(cells) + '</tr>')
    template = Template(Path(__file__).with_name('explorer.html.in').read_text(encoding='utf-8'))
    return template.substitute(
        title=escape(title), question=escape(question), finding=escape(finding),
        table_title=escape(table_title), help_text=escape(help_text), columns=columns,
        rows='\n'.join(rows), fragment=fragment, caption=escape(caption),
        hashes=escape(json.dumps(fingerprints, indent=2)),
    )


def overview(queries):
    eligible = [row for row in queries if row['status'] == 'eligible']
    matches = sum(row['top1_correct'] == 'True' for row in eligible)

    def score(value):
        return 'Not scored' if value == '' else f'{value:.5f}'

    rows = []
    for row in queries:
        rows.append([
            row['compound'], row['moa'], row['status'].replace('_', ' '),
            f"{row['positive_reference_count']} / {row['reference_count']}",
            score(row['average_precision']), score(row['random_ap_expectation']),
            row['nearest_compound'] or 'Not scored',
            {'True': 'Yes', 'False': 'No', '': 'Not scored'}[row['top1_correct']],
        ])
    finding = (f'For {matches} of {len(eligible)} scored queries, the closest reference shared the query annotation.'
               if eligible else 'No query has a score for this split.')
    return dict(
        title='Morphology retrieval benchmark',
        question='Which rankings exceed their random expectation?',
        finding=finding + f' The table retains all {len(queries)} test queries.',
        table_title='Results by query',
        help_text=('Compare observed average precision (AP) with the expected AP under random ordering. '
                   'Matching and total counts refer to the references retained for each query.'),
        headers=['Compound', 'Annotation', 'Status', 'Matching / total', 'Observed AP',
                 'Expected AP', 'Nearest compound', 'Top match'],
        records=rows,
    )


def render(queries: list[dict], fingerprints: dict, output: Path, *, html_only: bool = False) -> None:
    import plotly
    import plotly.graph_objects as go

    eligible = [r for r in queries if r['status'] == 'eligible']
    figure = go.Figure()
    for row in eligible:
        label = html.escape(row['compound'])
        figure.add_trace(go.Scatter(x=[row['random_ap_expectation'], row['average_precision']], y=[label, label],
            mode='lines', line=dict(color='#b9c5ce', width=3), showlegend=False, hoverinfo='skip'))
    for field, label, color, symbol in (
        ('random_ap_expectation', 'Random-order expectation', '#64748b', 'circle-open'),
        ('average_precision', 'Observed cosine retrieval', '#176b87', 'diamond'),
    ):
        custom = [[html.escape(r['moa']), r['positive_reference_count'], r['reference_count'], html.escape(r['nearest_compound']), r['top1_correct'], html.escape(r['group'])] for r in eligible]
        figure.add_trace(go.Scatter(x=[r[field] for r in eligible], y=[html.escape(r['compound']) for r in eligible], mode='markers', name=label,
            marker=dict(color=color, symbol=symbol, size=12, line=dict(width=2)), customdata=custom,
            hovertemplate='%{y}<br>AP %{x:.4f}<br>Annotation: %{customdata[0]}<br>Positive / total references: %{customdata[1]} / %{customdata[2]}<br>Nearest: %{customdata[3]}<br>Top-1 annotation match: %{customdata[4]}<br>Identity: %{customdata[5]}<extra>' + label + '</extra>'))
    figure.update_layout(template='plotly_white', width=1180, height=max(725, len(eligible) * 36 + 305),
        title=f'Retrieval depends on the query: {len(eligible)} / {len(queries)} eligible',
        font=dict(family='Arial', size=14), margin=dict(l=180, r=50, t=85, b=180),
        legend=dict(orientation='h', y=-0.12, yanchor='top'), xaxis=dict(title='Average precision (AP)', range=[0, 1.02]),
        yaxis=dict(title='', categoryorder='array', categoryarray=[html.escape(r['compound']) for r in reversed(eligible)]))
    figure.add_annotation(x=0, y=-0.24, xref='paper', yref='paper', xanchor='left', yanchor='top', showarrow=False, align='left', font=dict(size=12),
        text='Query-specific chance expectations are not confidence intervals. Annotation similarity does not establish mechanism.<br>Identity and shared-plate-map exclusions remain; unscored queries stay in the HTML table.')
    if not eligible:
        figure.add_annotation(text='No eligible queries; inspect the status table below.', xref='paper', yref='paper', x=0.5, y=0.5, showarrow=False)
    caption = ('Each connector compares observed average precision with the complete-random-ranking expectation for that query’s retained gallery. '
        'Own-identity and shared-plate-map exclusions remain in force. The random expectation is not a confidence interval or a biological null test. '
        'An annotation match does not demonstrate a molecular target or mechanism. Ineligible queries remain in the table and are not plotted as zero. '
        'The chart preserves saved query order and shows no classifier results; no model was refit.')
    output.mkdir(parents=True, exist_ok=True)
    fragment = figure.to_html(full_html=False, include_plotlyjs=True, div_id='retrieval-query-explorer', config={'displaylogo': False, 'responsive': True})
    content = page(fragment, caption, fingerprints, **overview(queries))
    (output / 'query-explorer.html').write_text(content, encoding='utf-8')
    if not html_only:
        figure.write_image(str(output / 'query-explorer.png'), scale=1.5)
    (output / 'source-manifest.json').write_text(json.dumps({'schema_version': 1, 'plotly_version': plotly.__version__, 'source_sha256_lf_normalized': fingerprints, 'queries': len(queries), 'eligible': len(eligible), 'scope': caption}, indent=2) + '\n', encoding='utf-8')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results-dir', type=Path, default=ROOT / 'results')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'docs/figures/query-explorer')
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--html-only', action='store_true', help='Write the HTML and manifest without rendering a PNG')
    args = parser.parse_args()
    queries, fingerprints = load_results(args.results_dir)
    if not args.check_only:
        render(queries, fingerprints, args.output_dir, html_only=args.html_only)
    print(json.dumps({'queries': len(queries), 'eligible': sum(r['status'] == 'eligible' for r in queries), 'validated': True}))


if __name__ == '__main__':
    main()
