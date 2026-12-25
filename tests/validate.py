"""Headless GtkCssProvider validation in a fresh process per ABI."""
import ctypes as C
import sys

version,filename=sys.argv[1:]
try:
    gtk=C.CDLL({'3':'libgtk-3.so.0','4':'libgtk-4.so.1'}[version])
except OSError:
    sys.exit(77)
ptr=C.c_void_p
gtk.gtk_css_provider_new.restype=ptr
provider=ptr(gtk.gtk_css_provider_new())
errors=[]


class Error(C.Structure):
    _fields_=[('domain',C.c_uint),('code',C.c_int),('message',C.c_char_p)]


@C.CFUNCTYPE(None,ptr,ptr,C.POINTER(Error),ptr)
def report(provider,section,error,data):
    errors.append(error.contents.message.decode())


gtk.g_signal_connect_data(provider,b'parsing-error',report,None,None,0)
gtk.gtk_css_provider_load_from_path(provider,filename.encode(),None)
if errors:
    sys.exit('\n'.join(errors))
