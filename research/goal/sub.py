"""Text replacement in the tree's files for the one-off edit scripts of this folder."""
import os
import time


def sub(path, old, new, count=1, skip_done=True):
    """Replace old with new in a file (CRLF kept), written through a temp file and renamed over it.
    A replacement already made (new there, old gone) is skipped, so a script can be run again."""
    s = open(path, encoding='utf8', newline='').read()
    if '\r\n' in s:
        old, new = old.replace('\n', '\r\n'), new.replace('\n', '\r\n')
    if skip_done and s.count(old) == 0 and new in s:
        return
    assert s.count(old) == count, (path, s.count(old), old[:70])
    tmp = path + '.sub.tmp'
    with open(tmp, 'w', encoding='utf8', newline='') as f:
        f.write(s.replace(old, new))
    for _ in range(20):
        try:
            os.replace(tmp, path)
            return
        except OSError:
            time.sleep(.3)
    raise OSError('cannot replace ' + path)
