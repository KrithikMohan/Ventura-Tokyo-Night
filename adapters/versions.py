"""Conservative gates on versions the operator explicitly supplies."""
import re


def compatible(target, version):
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+){0,4}', version):
        raise ValueError('Expected dotted numeric version')
    major, minor, *_ = tuple(map(int, version.split('.'))) + (0,)
    if target == 'gtk3':
        return major == 3 and minor == 24
    if target == 'gtk4':
        return major == 4
    if target == 'rounding':
        return (major, minor) == (51, 4)
    if target == 'layout':
        return major == 51
    if target == 'qt6-wayland':
        return major == 6
    # DOM changes and IDE build numbers cannot be inferred safely from a release number alone.
    return None
