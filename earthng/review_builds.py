"""Pack rebuilds asked for by the hub's closed periods (1.3, EarthNG-site worker/reviews.ts) into the
one existing queue (cloud_queue.py). Nothing here builds, publishes or talks to the network: `pull`
takes the list the hub returned and decides which jobs to add or cancel.

Rules (EarthNG-site docs/OPUS_1_3_COMMUNITY.md, section 4):
- one job per pack and fingerprint, whatever state an earlier job with that fingerprint is in;
- never `web_request`: that path skips a country that is already published;
- a newer generation for a pack cancels the older one that has not started; a running one finishes;
- an older generation never comes after a newer one already in the queue;
- jobs of other kinds and other people's pack jobs are left as they are.
"""
import re

FINGERPRINT = re.compile(r'[0-9a-f]{64}')
PACK = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}')


def _review(job):
    review = job.get('review_build')
    return review if isinstance(review, dict) else None


def checked(build):
    """The fields a queue job may carry, or None for a row that is not a pending rebuild."""
    if not isinstance(build, dict) or build.get('status') != 'pending':
        return None
    pack, fingerprint, generation = build.get('pack'), build.get('fingerprint'), build.get('generation')
    if not (isinstance(pack, str) and PACK.fullmatch(pack) and isinstance(fingerprint, str) and FINGERPRINT.fullmatch(fingerprint)
            and isinstance(generation, int) and generation > 0):
        return None
    layers = build.get('layers') if isinstance(build.get('layers'), list) else []
    sections = build.get('sections') if isinstance(build.get('sections'), list) else []
    return {'id': build.get('id'), 'pack': pack, 'fingerprint': fingerprint, 'generation': generation,
            'window': build.get('window_id'), 'sections': [s for s in sections if isinstance(s, str)],
            'layers': [{'slug': l.get('slug'), 'revision': l.get('revision'), 'zipSha256': l.get('zipSha256'),
                        'bounds': l.get('bounds') if _box(l.get('bounds')) else None, 'global': l.get('global') is True}
                       for l in layers if isinstance(l, dict)]}


def _box(value):
    return (isinstance(value, list) and len(value) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
            and -180 <= value[0] <= 180 and -180 <= value[2] <= 180 and -90 <= value[1] <= value[3] <= 90)


def pull(queue, builds, emit=print):
    """Add a `pack` job for each new pending rebuild; returns (added, cancelled) job names."""
    every = [(state, job) for state in ('pending', 'running', 'done', 'failed') for job in queue.jobs(state)]
    seen = {_review(job)['fingerprint'] for _, job in every if _review(job)}
    newest = {}
    for state, job in every:
        review = _review(job)
        if review and state in ('pending', 'running', 'done'):
            newest[review['pack']] = max(newest.get(review['pack'], 0), review['generation'])
    wanted = sorted(filter(None, map(checked, builds)), key=lambda b: (b['pack'], b['generation']))
    added, cancelled = [], []
    for build in wanted:
        if build['fingerprint'] in seen:
            continue
        if build['generation'] <= newest.get(build['pack'], 0):
            emit(f"skip {build['pack']} generation {build['generation']}: a newer one is already queued")
            continue
        for job in queue.jobs('pending'):
            review = _review(job)
            if review and review['pack'] == build['pack'] and review['generation'] < build['generation']:
                queue.cancel(job['name'])
                cancelled.append(job['name'])
                emit(f"cancel {job['name']}: generation {build['generation']} replaces it")
        job = queue.add('pack', place=build['pack'], why='edits', review_build=build)
        seen.add(build['fingerprint'])
        newest[build['pack']] = build['generation']
        added.append(job['name'])
        emit(f"queued {job['name']} for {len(build['layers'])} layers in {', '.join(build['sections']) or 'the pack'}")
    return added, cancelled


def main(argv=None):
    """python earthng/review_builds.py pull: the hub's pending builds into this machine's queue."""
    import argparse
    import cloud_queue
    import hub_client
    parser = argparse.ArgumentParser(description='Pack rebuilds for shared edits into the queue.')
    parser.add_argument('command', choices=['pull'])
    parser.add_argument('--hub', default=hub_client.HUB)
    args = parser.parse_args(argv)
    added, cancelled = pull(cloud_queue.Queue(), hub_client.builds(hub_client.fleet_key(), args.hub))
    print(f'{len(added)} added, {len(cancelled)} cancelled')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
