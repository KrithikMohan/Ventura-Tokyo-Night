"""Offline design validation and vector/raster rendering."""
import json
import re
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUTTONS = ('close', 'minimize', 'maximize', 'restore')
STATES = ('', '-hover', '-pressed', '-inactive', '-inactive-hover', '-inactive-pressed', '-symbol')


def validate(c):
    def keys(obj, names):
        if not isinstance(obj, dict) or set(obj) != set(names.split()):
            raise ValueError(f'Expected keys {names}')

    keys(c, 'colors geometry behavior rounding alignment')
    colors, g, b, r, a = (c[k] for k in ('colors','geometry','behavior','rounding','alignment'))
    keys(colors, 'close minimize maximize inactive symbol')
    keys(g, 'diameter hitbox_width hitbox_height center_spacing visible_gap group_offset symbol_size gtk3_adjacent gtk4_border_spacing')
    keys(b, 'duration_ms symbols_on_hover inactive_muted pressed_opacity')
    keys(r, 'custom-style corner-radius round-maximized round-libadwaita-apps round-libhandy-apps')
    keys(a, 'first_button_center firefox_offset_x chromium_margin_left_adjust')
    for k, v in a.items():
        if type(v) not in (int, float) or not 0 <= v <= 64:
            raise ValueError(k)
    if any(not re.fullmatch('#[0-9a-fA-F]{6}', str(v)) for v in colors.values()):
        raise ValueError('Expected #RRGGBB')
    for k,v in {**g,'duration_ms':b['duration_ms'],'corner-radius':r['corner-radius']}.items():
        if type(v) is not int or not (-10 if k=='gtk3_adjacent' else 0) <= v <= (2000 if k=='duration_ms' else 128):
            raise ValueError(k)
    if any(type(v) is not bool for k,v in {**b,**r}.items() if k not in ('duration_ms','pressed_opacity','corner-radius')):
        raise ValueError('Expected boolean')
    if type(b['pressed_opacity']) not in (float,int) or not 0 < b['pressed_opacity'] <= 1:
        raise ValueError('pressed_opacity')
    w,h,d = g['hitbox_width'],g['hitbox_height'],g['diameter']
    if min(w,h)<20 or not 0 < g['symbol_size'] <= d <= min(w,h):
        raise ValueError('Invalid hitbox or symbol')
    if g['center_spacing'] != d+g['visible_gap'] or g['center_spacing'] != w+g['gtk4_border_spacing']:
        raise ValueError('center_spacing must equal diameter + visible_gap and hitbox_width + gtk4_border_spacing')
    return c


def config():
    raw = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
    # Resolve shared palette references from the single authoritative source
    # (`theme/tokens.json`) so existing adapters and tests continue receiving
    # exact #RRGGBB strings with zero duplicated hex values.
    colors = raw.get('colors')
    if isinstance(colors, dict) and any(isinstance(v, str) and v.startswith('$') for v in colors.values()):
        from theme import load_tokens, resolve_value
        tokens = load_tokens()
        raw['colors'] = {
            k: (resolve_value(tokens, v)[0] if isinstance(v, str) and v.startswith('$') else v)
            for k, v in colors.items()
        }
    return validate(raw)


def color(c, name, inactive=False):
    if inactive and c['behavior']['inactive_muted']:
        return c['colors']['inactive']
    return c['colors']['maximize' if name=='restore' else name]


# Strokes in an 8-unit square, shared by SVG and PNG.
LINES = {
    'close': [(1,1,7,7),(1,7,7,1)],
    'minimize': [(1,4,7,4)],
    'maximize': [(1,4,1,1),(1,1,4,1),(4,7,7,7),(7,7,7,4)],
    'restore': [(1,3,3,3),(3,3,3,1),(5,7,5,5),(5,5,7,5)]
}


def stroke(x,y,line):
    a,b,u,v=line
    dx,dy=u-a,v-b
    t=max(0,min(1,((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy)))
    return (x-a-t*dx)**2+(y-b-t*dy)**2 <= .65**2


def png(w,h,sample):
    def chunk(tag,data):
        return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
    raw=bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            pixels=[sample(x+(i+.5)/4,y+(j+.5)/4) for i in range(4) for j in range(4)]
            hits=[p for p in pixels if p]
            if hits:
                raw.extend(round(sum(channel)/len(hits)) for channel in zip(*hits))
                raw[-1]=round(raw[-1]*len(hits)/16)
            else:
                raw.extend(bytes(4))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))
            +chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b''))


def assets(c, raster=True):
    g,b=c['geometry'],c['behavior']
    size=g['symbol_size']
    for name,lines in LINES.items():
        for state in STATES:
            symbol=state=='-symbol'
            w,h=(size,size) if symbol else (g['hitbox_width'],g['hitbox_height'])
            r=g['diameter']/2
            fill=color(c,name,'inactive' in state)
            ink=c['colors']['symbol']
            alpha=b['pressed_opacity'] if 'pressed' in state else 1
            show=symbol or not b['symbols_on_hover'] or state.endswith(('hover','pressed'))
            body='' if symbol else f'<circle cx="{w/2}" cy="{h/2}" r="{r}" fill="{fill}"/>'
            if show:
                path=' '.join(f'M{a} {y}L{u} {v}' for a,y,u,v in lines)
                body+=f'<path transform="translate({(w-size)/2} {(h-size)/2}) scale({size/8})" d="{path}" stroke="{ink}" stroke-width="1.3" stroke-linecap="round"/>'
            stem='assets/'+name+state
            yield stem+'.svg', f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><g opacity="{alpha}">{body}</g></svg>\n'.encode()
            if raster:
                def sample(x,y):
                    x,y=x-w/2,y-h/2
                    if show and any(stroke(x*8/size+4,y*8/size+4,l) for l in lines):
                        rgb=ink
                    elif not symbol and x*x+y*y<=r*r:
                        rgb=fill
                    else:
                        return None
                    return (*bytes.fromhex(rgb[1:]),round(255*alpha))
                yield stem+'.png',png(w,h,sample)
