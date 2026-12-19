"""Compare HarfBuzz and Cairo glyph IDs for a Pango font on Windows.

Use Python 3.9 or newer matching the DLL architecture. See README.md for samples.
"""
import argparse
import ctypes as C
import hashlib
from pathlib import Path
import os
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('bundle', type=Path, help='Trusted directory containing the Pango DLLs')
parser.add_argument('backend', choices=['win32', 'fc'])
parser.add_argument('--demo', choices=['hack', 'fira'], help='Force a private GDI collision using a pinned sample')
parser.add_argument('--png', type=Path, help='Save a fixed sample, with regular, bold and Arial rows')
parser.add_argument('--font', action='append', help='Additional font description for the numeric comparison')
args = parser.parse_args()
root = args.bundle.resolve(strict=True)
if args.png and args.png.exists():
    sys.exit('Choose a new PNG path to avoid overwriting a file.')
os.environ['PANGOCAIRO_BACKEND'] = args.backend
dll_dir = os.add_dll_directory(str(root))
P, I, U, S, D = C.c_void_p, C.c_int, C.c_uint, C.c_char_p, C.c_double

def load(name):
    return C.CDLL(str(root / (name + '.dll')))

def api(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args
    return fn

pango, pc, cairo, hb, gobj, glib = map(load, [
    'pango-1.0-0', 'pangocairo-1.0-0', 'cairo-2', 'harfbuzz', 'gobject-2.0-0', 'glib-2.0-0'])
class Glyph(C.Structure):
    _fields_ = [('index', C.c_ulong), ('x', D), ('y', D)]

def version(lib, prefix):
    return api(lib, prefix + '_version_string', S)().decode()

print('Pango', version(pango,'pango'), 'Cairo', version(cairo,'cairo'), 'HarfBuzz', version(hb,'hb'))
print('hb_directwrite_face_create exported:', hasattr(hb, 'hb_directwrite_face_create'))
def private_test_font():
    """Give a test font the target family name in memory, for this process's GDI only."""
    import struct
    samples = {
        'hack': ('hack.ttf', '15f55cc0c85a2988d2b4b3a8cdb5d77fdfbaf319e1bb5309d725db9818fb7125'),
        'fira': ('fira-v3.4.0.ttf', '29B619655612CB273E034737408B9508A04BEB63C1DDBDFAA9A6846C409C7A2E'.lower()),
    }
    filename, expected = samples[args.demo]
    path = Path(__file__).with_name(filename)
    if not path.is_file():
        sys.exit(f'Missing demo sample {filename}, see README.md')
    data = bytearray(path.read_bytes())
    if hashlib.sha256(data).hexdigest() != expected:
        sys.exit('Unexpected demo sample checksum.')

    def read(fmt, pos):
        return struct.unpack_from('>' + fmt, data, pos)
    def checksum(b):
        b += b'\0' * (-len(b) % 4)
        return sum(w[0] for w in struct.iter_unpack('>I', b)) & 0xffffffff
    tables = {}
    for i in range(read('H', 4)[0]):
        pos = 12 + 16*i
        tag, _, offset, size = read('4sIII', pos)
        tables[tag] = pos, offset, size
    # Match the GDI selection criteria of the target face (regular, proportional).
    seg = Path(os.environ['WINDIR'], 'Fonts', 'segoeui.ttf').read_bytes()
    for i in range(struct.unpack_from('>H', seg, 4)[0]):
        tag, _, start, length = struct.unpack_from('>4sIII', seg, 12 + 16*i)
        if tag not in (b'OS/2', b'post') or tag not in tables:
            continue
        header, offset, size = tables[tag]
        if tag == b'OS/2':
            data[offset+4:offset+8] = seg[start+4:start+8]
            data[offset+30:offset+42] = seg[start+30:start+42]
            data[offset+62:offset+64] = seg[start+62:start+64]
        else:
            data[offset+12:offset+16] = b'\0'*4
        struct.pack_into('>I', data, header+4, checksum(data[offset:offset+size]))
    pos, offset, size = tables[b'name']
    _, count, storage = read('HHH', offset)
    # Rebuild string storage in memory, including shared strings.
    name = data[offset:offset+storage]
    for i in range(count):
        entry = offset + 6 + i*12
        platform, _, _, kind, length, start = read('6H', entry)
        pos0 = offset + storage + start
        value = data[pos0:pos0+length]
        if kind in (1, 4, 16, 21):
            value = 'Segoe UI'.encode('utf-16-be' if platform in (0, 3) else 'ascii')
        struct.pack_into('>HH', name, entry-offset+8, len(value), len(name)-storage)
        name.extend(value)
    data.extend(b'\0' * (-len(data) % 4))
    struct.pack_into('>III', data, pos+4, checksum(name), len(data), len(name))
    data.extend(name)
    data.extend(b'\0' * (-len(data) % 4))
    adjustment = tables[b'head'][1]+8
    struct.pack_into('>I', data, adjustment, 0)
    struct.pack_into('>I', data, adjustment, (0xb1b0afba-checksum(data)) & 0xffffffff)
    add = api(C.windll.gdi32, 'AddFontMemResourceEx', P, S, U, P, C.POINTER(U))
    count = U()
    if not add(bytes(data), len(data), None, C.byref(count)):
        sys.exit('Failed to load private font')
    print('Synthetic test, private GDI font:', path.name)
if args.demo:
    private_test_font()

fm = api(pc, 'pango_cairo_font_map_get_default', P)()
if not fm:
    sys.exit('Failed to initialize font map')
print('Font map:', api(gobj, 'g_type_name_from_instance', S, P)(fm).decode())
ctx = api(pango, 'pango_font_map_create_context', P, P)(fm)
from_string = api(pango, 'pango_font_description_from_string', P, S)
free_desc = api(pango, 'pango_font_description_free', None, P)
load_font = api(pango, 'pango_context_load_font', P, P, P)
describe = api(pango, 'pango_font_describe', P, P)
to_string = api(pango, 'pango_font_description_to_string', P, P)
free = api(glib, 'g_free', None, P)
unref = api(gobj, 'g_object_unref', None, P)
get_hb = api(pango, 'pango_font_get_hb_font', P, P)
nominal = api(hb, 'hb_font_get_nominal_glyph', I, P, U, C.POINTER(U))
get_scaled = api(pc, 'pango_cairo_font_get_scaled_font', P, P)
get_type = api(cairo, 'cairo_scaled_font_get_type', I, P)
lookup = api(cairo, 'cairo_scaled_font_text_to_glyphs', I, P, D, D, S, I,
             C.POINTER(C.POINTER(Glyph)), C.POINTER(I), P, P, P)
free_glyphs = api(cairo, 'cairo_glyph_free', None, C.POINTER(Glyph))
get_face = api(hb, 'hb_font_get_face', P, P)
get_name = api(hb, 'hb_ot_name_get_utf8', U, P, U, P, C.POINTER(U), S)
def cairo_id(sf, char):
    glyphs, count = C.POINTER(Glyph)(), I()
    status = lookup(sf, 0, 0, char.encode(), -1, C.byref(glyphs), C.byref(count), None, None, None)
    try:
        return glyphs[0].index if not status and count.value == 1 else None
    finally:
        free_glyphs(glyphs)

sample = '0123456789ABCabcdefilI'
for spec in ['Segoe UI 9', 'Segoe UI Bold 9', 'Arial 9'] + (args.font or []):
    desc = from_string(spec.encode())
    font = load_font(ctx, desc)
    free_desc(desc)
    if not font:
        print(spec, 'unavailable')
        continue
    used = describe(font)
    name = to_string(used)
    print('\nRequested:', spec, 'Pango:', C.string_at(name).decode())
    free(name)
    free_desc(used)
    hbf, sf = get_hb(font), get_scaled(font)
    if not hbf or not sf:
        print('Font unavailable')
        unref(font)
        continue
    buf = C.create_string_buffer(256)
    get_name(get_face(hbf), 6, None, C.byref(U(len(buf))), buf)
    print('HB PostScript name:', buf.value.decode(), 'Cairo backend:',
          {1:'FreeType',2:'GDI',5:'DirectWrite'}.get(get_type(sf), get_type(sf)))
    ids, drawn, mismatches = [], [], []
    for char in sample:
        gid = U()
        found = nominal(hbf, ord(char), C.byref(gid))
        a = gid.value if found else None
        b = cairo_id(sf, char)
        ids.append(a)
        drawn.append(b)
        if a != b or not a:
            mismatches.append(char)
    print('Sample:', sample, '\nHB:   ', *ids, '\nCairo:', *drawn)
    print('Different or missing:', ''.join(mismatches) or 'none')
    unref(font)
unref(ctx)

def render():
    make = api(cairo, 'cairo_image_surface_create', P, I, I, I)
    surface = make(0, 710, 125)
    cr = api(cairo, 'cairo_create', P, P)(surface)
    rgb = api(cairo, 'cairo_set_source_rgb', None, P, D, D, D)
    rgb(cr, 1,1,1)
    api(cairo, 'cairo_paint', None, P)(cr)
    rgb(cr, 0,0,0)
    layout = api(pc, 'pango_cairo_create_layout', P, P)(cr)
    for i, spec in enumerate(['Segoe UI 15', 'Segoe UI Bold 15', 'Arial 15']):
        desc = from_string(spec.encode())
        api(pango, 'pango_layout_set_font_description', None, P, P)(layout, desc)
        free_desc(desc)
        sample_text = r'Cache  0123456789  123 kB  C:\Temp\abcdef01234.png'
        api(pango, 'pango_layout_set_text', None, P, S, I)(layout, sample_text.encode(), -1)
        api(cairo, 'cairo_move_to', None, P, D, D)(cr, 10, i*38+6)
        api(pc, 'pango_cairo_show_layout', None, P, P)(cr, layout)
    target = str(args.png).encode()
    status = api(cairo, 'cairo_surface_write_to_png', I, P, S)(surface, target)
    if status:
        sys.exit(f'PNG write failed: {status}')
    unref(layout)
    api(cairo, 'cairo_destroy', None, P)(cr)
    api(cairo, 'cairo_surface_destroy', None, P)(surface)
if args.png:
    render()
