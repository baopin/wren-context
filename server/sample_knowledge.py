"""Bind verified sample knowledge to the corresponding semantic models at setup."""
import json
from pathlib import Path

ASSETS = Path(__file__).parent / 'samples'
# Only reviewed packs matching the local semantic model can supply instructions.
PACKS = frozenset({'ecommerce', 'supply-chain', 'credit-card', 'human-resources'})
BEGIN = '<!-- begin: agent-managed (regenerated on publish) -->'
END = '<!-- end: agent-managed -->'


def overview(dataset, rules, pairs):
    return (f"## Folders\n\n"
            f"- **`rules/`** — rules the agent follows when generating SQL. {rules} "
            f"{'rule' if rules == 1 else 'rules'} seeded from {dataset.upper()}.\n"
            f"- **`sql/`** — worked question-to-SQL examples. {pairs} "
            f"{'pair' if pairs == 1 else 'pairs'} seeded from {dataset.upper()}.")


def documents(dataset, models):
    # Trusted assets only. SQL targets the names in the published model, not the original CSV.
    if dataset not in PACKS:
        return
    spec = json.loads((ASSETS / (dataset + '.json')).read_text(encoding='utf-8'))
    if spec['dataset'] != dataset or not set(spec['requires']).issubset(models):
        raise ValueError('Sample knowledge model mismatch')
    rules, pairs = spec['instructions'], spec['sql_pairs']
    template = (ASSETS / 'README.template').read_text(encoding='utf-8')
    yield Path('README.md'), template.replace('{folders}', overview(dataset, len(rules), len(pairs)))
    header = '---\n# Generated during project setup or migration — do not edit\n'
    for rule in rules:
        name = rule['name']
        yield Path('rules', rule['slug'] + '.md'), (
            f'{header}type: instruction\nname: {json.dumps(name)}\napply_when: always\n'
            'usage_notes: "[Scope: SQL] Applies when generating SQL."\n---\n\n'
            f'# {name}\n\n{rule["body"]}\n\n## Usage notes\n\n[Scope: SQL] Applies when generating SQL.\n')
    for pair in pairs:
        name, question = pair['name'], pair['question']
        yield Path('sql', pair['slug'] + '.md'), (
            f'{header}type: sql-pair\nname: {json.dumps(name)}\nquestion: {json.dumps(question)}\n'
            f'usage_notes: ""\n---\n\n# {name}\n\n## Question\n\n{question}\n\n'
            f'## Answer\n\n```sql\n{pair["sql"]}\n```\n')


def refresh_overview(root, dataset):
    """Only the marked section is managed. Never recreate removed documents on publish."""
    if dataset not in PACKS:
        return
    from .storage import atomic
    folder = root / 'knowledge'
    readme = folder / 'README.md'
    if not readme.is_file() or readme.is_symlink():
        return
    text = readme.read_text(encoding='utf-8')
    head, start, rest = text.partition(BEGIN)
    _, end, tail = rest.partition(END)
    if not start or not end:
        return
    def count(key):
        return sum(1 for f in (folder / key).rglob('*.md') if f.is_file() and not f.is_symlink())
    summary = overview(dataset, count('rules'), count('sql'))
    updated = f'{head}{start}\n{summary}\n{end}{tail}'
    if updated != text:
        atomic(readme, updated)
