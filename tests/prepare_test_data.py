"""Build the local test fixture from an existing SpireAdvisor vocab directory."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vocab', type=Path, required=True,
                        help='SpireAdvisor vocab directory containing the three JSON files')
    parser.add_argument('--output', type=Path,
                        default=Path(__file__).resolve().parent / 'data' / 'knowledge.json')
    args = parser.parse_args()
    sources = {
        'vocab': ('vocab.json', 'categories', (
            'card', 'relic', 'var_name', 'enchantment', 'event_option_key',
            'rest_option', 'potion', 'shop_section', 'enum:RoomType',
            'enum:RelicStatus', 'enum:RewardType',
        )),
        'catalog': ('catalog.json', 'categories', ('relic', 'card', 'potion')),
        'texts': ('fair-localization-eng.json', 'tables', ('events', 'cards', 'potions')),
    }
    result = {}
    for key, (filename, section, fields) in sources.items():
        path = args.vocab / filename
        source = json.loads(path.read_text(encoding='utf-8'))[section]
        if not isinstance(source, dict):
            raise ValueError(f'{path}: expected a mapping at {section}')
        result[key] = {field: source[field] for field in fields}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Prepared local test data: {args.output.resolve()}')


if __name__ == '__main__':
    main()
