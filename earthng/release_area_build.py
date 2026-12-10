"""Build one area with a release checkout of the builder. release_area.py runs it; not for hand use.

It runs from this (orchestration) checkout but imports the builder only from the release worktree
named in its argument: this file's own folder is taken off sys.path first, so not one module of the
newer code reaches the build. The last line of output is `RESULT <json>`.
"""
import json
import sys
from pathlib import Path


def main():
    args = json.loads(sys.argv[1])
    here = Path(__file__).resolve().parent
    sys.path[:] = [p for p in sys.path if Path(p or '.').resolve() != here]
    release = Path(args['release_root'])
    sys.path.insert(0, str(release / 'earthng'))

    import area_plan
    import country_fetch
    import places
    import selection_build

    for module in (area_plan, country_fetch, places, selection_build):
        if Path(module.__file__).resolve().parent != (release / 'earthng').resolve():
            raise SystemExit(f'{module.__name__} was not imported from the release worktree')
    catalogue = places.load_index(release)
    by_id = places.by_id(catalogue)
    boundaries = places.load_boundaries(release)
    try:
        plan = area_plan.plan(boundaries, by_id, box=args['bounds'])
    except ValueError as error:
        print('RESULT ' + json.dumps({'refused': str(error)}), flush=True)
        return 0
    limit = 4 * 2**30
    for key in dict.fromkeys(part['place'] for part in plan['parts']):
        size = country_fetch.pbf_size(by_id[key]) if hasattr(country_fetch, 'pbf_size') else None
        if size is not None and size > limit:
            print('RESULT ' + json.dumps({'refused': f'the source {key} is larger than the public build limit'}), flush=True)
            return 0
    print(f"plan: {len(plan['parts'])} part(s), {plan['km2']} km², uncovered {plan['uncovered_km2']} km²", flush=True)
    paths = selection_build.build(plan, by_id, args['mods'], release, allow_pbf=True, emit=lambda line: print(line, flush=True))
    sources = []
    for key in dict.fromkeys(part['place'] for part in plan['parts']):
        pbf = country_fetch.pbf_path(release, places.slug(key))
        stamp = None
        if pbf.is_file():
            import datetime
            stamp = datetime.datetime.fromtimestamp(pbf.stat().st_mtime, datetime.timezone.utc).strftime('%Y-%m-%d')
        sources.append({'place': key, 'pbf': by_id[key].get('pbf'), 'date': stamp})
    print('RESULT ' + json.dumps({'paths': [str(p) for p in paths], 'sources': sources,
                                  'parts': [p['section']['id'] for p in plan['parts']],
                                  'km2': plan['km2'], 'uncovered_km2': plan['uncovered_km2']}), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
