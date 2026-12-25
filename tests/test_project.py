import contextlib
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import deployment
import main
from adapters import render, TARGETS
from design import assets, config, validate, ROOT


class Offline(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.out=self.root/'generated'
        self.env={'HOME':temp.name,'XDG_CONFIG_HOME':temp.name+'/config','XDG_STATE_HOME':temp.name+'/state',
                  'XDG_DATA_HOME':temp.name+'/data','GSETTINGS_BACKEND':'memory','DBUS_SESSION_BUS_ADDRESS':'disabled:'}
        for p in (patch.dict(os.environ,self.env,clear=True),patch.object(main,'OUTPUT',self.out)):
            p.start()
            self.addCleanup(p.stop)

    def cli(self,*args):
        log=io.StringIO()
        with patch.object(sys,'argv',['main.py',*args]),contextlib.redirect_stdout(log):
            main.run()
        return log.getvalue()

    def test_config(self):
        for key,value in [('center_spacing',9),('diameter',100),('hitbox_width',False),('spacing',7)]:
            c=config()
            c['geometry'][key]=value
            with self.assertRaises(ValueError):
                validate(c)
        c=config()
        c['colors']['close']='red'
        with self.assertRaises(ValueError):
            validate(c)

    def test_images(self):
        c=config()
        files=dict(assets(c))
        self.assertEqual(len(files),56)
        for path,data in files.items():
            size=8 if 'symbol' in path else 20
            if path.endswith('.svg'):
                svg=ET.fromstring(data)
                self.assertEqual(svg.get('viewBox'),f'0 0 {size} {size}')
                if 'symbol' not in path:
                    circle=svg.find('.//{*}circle')
                    self.assertEqual(float(circle.get('r')),6.5)
                    name=Path(path).stem.split('-')[0]
                    key='inactive' if 'inactive' in path else name.replace('restore','maximize')
                    self.assertEqual(circle.get('fill'),c['colors'][key])
            else:
                self.assertEqual(struct.unpack('>II',data[16:24]),(size,size))
        self.assertNotEqual(files['assets/maximize-hover.svg'],files['assets/restore-hover.svg'])

    def test_templates(self):
        report=self.cli('list-targets')
        for target in TARGETS:
            self.assertIn(target,report)
            files=dict(render(config(),target))
            self.assertTrue(any(not p.startswith('assets/') for p in files) or target=='assets')
            for name,data in files.items():
                if name.endswith('.py'):
                    compile(data,name,'exec')
                if not name.endswith('.png'):
                    self.assertNotRegex(data,rb'@[a-z_]+@')
                if name.endswith('.json'):
                    json.loads(data)
                if name=='buttons.css':
                    self.assertEqual(data.count(b'{'),data.count(b'}'))
                    for path in re.findall(r'url\("([^"]+)"\)',data.decode()):
                        if not path.startswith("chrome:"):
                            self.assertTrue(path in files,path)
        self.assertIn('messenger.xhtml',dict(render(config(),'thunderbird'))['buttons.css'].decode())

    def test_deployment(self):
        for target in ('gtk3','gtk4'):
            self.cli('generate','--target',target)
        path=self.root/'config/gtk-4.0/gtk.css'
        path.parent.mkdir(parents=True)
        old=b"@import 'colors.css';\n/* unrelated */\n"
        path.write_bytes(old)
        self.cli('apply','--dry-run')
        self.assertEqual(path.read_bytes(),old)
        self.assertFalse(deployment.journals())
        self.cli('apply','--all-compatible')
        updated=path.read_bytes()
        self.assertLess(updated.index(b"@import 'colors.css';"),updated.index(deployment.IMPORT))
        self.assertTrue(updated.endswith(b'/* unrelated */\n'))
        self.assertIn('No changes',self.cli('apply','--all-compatible'))
        self.assertEqual(len(deployment.journals()),1)
        self.cli('restore','--dry-run')
        self.assertNotEqual(path.read_bytes(),old)
        self.cli('restore')
        self.assertEqual(path.read_bytes(),old)
        self.assertFalse((self.root/'config/gtk-3.0/gtk.css').exists())

    def test_profile_conflict(self):
        self.cli('generate','--target','firefox')
        args=('apply','--target','firefox','--profile',str(self.root))
        self.cli(*args)
        path=self.root/'chrome/userChrome.css'
        path.write_text('edited')
        with self.assertRaises(ValueError):
            self.cli('restore')
        with self.assertRaises(ValueError):
            self.cli(*args)

    def test_settings(self):
        self.cli('generate','--target','rounding')
        with self.assertRaises(ValueError):
            self.cli('apply','--target','rounding')
        self.cli('generate','--target','layout')
        state={'button-layout':b"':close'"}
        def fake(kind,key,new=None):
            if new is not None:
                state[key]=new
            return state[key]
        with patch.object(deployment,'settings',fake):
            self.cli('apply','--target','layout')
            self.assertIn(b'minimize',state['button-layout'])
            self.cli('restore')
            self.assertEqual(state['button-layout'],b"':close'")

    def validator(self,v):
        self.cli('generate','--target','gtk'+v)
        result=subprocess.run([sys.executable,str(ROOT/'tests/validate.py'),v,str(self.out/('gtk'+v)/'buttons.css')],cwd=self.root)
        if result.returncode==77:
            self.skipTest('No GtkCssProvider')
        self.assertEqual(result.returncode,0)

    def test_gtk3(self):
        self.validator('3')

    def test_gtk4(self):
        self.validator('4')

    def test_versions(self):
        from adapters.versions import compatible
        self.assertTrue(compatible('gtk3','3.24.52'))
        self.assertFalse(compatible('gtk3','3.18'))
        self.assertTrue(compatible('gtk4','4.24.2'))
        self.assertFalse(compatible('gtk4','3.24'))
        self.assertTrue(compatible('rounding','51.4'))
        self.assertFalse(compatible('rounding','51.2'))
        self.assertIsNone(compatible('firefox','162.0.2'))

    def test_update(self):
        args=('apply','--target','gtk4')
        gen=('generate','--target','gtk4')
        self.cli(*gen)
        self.cli(*args)
        path=self.root/'config/gtk-4.0/ventura-tokyo-night/buttons.css'
        old=path.read_bytes()
        c=config()
        c['colors']['close']='#112233'
        with patch.object(main,'config',return_value=c):
            self.cli(*gen)
            self.cli(*args)
            self.assertIn(b'#112233',path.read_bytes())
            self.cli('restore')
            self.assertEqual(old,path.read_bytes())
            path.write_text('local')
            with self.assertRaises(ValueError):
                self.cli(*args)

    def test_compile_swing(self):
        self.cli('generate','--target','java')
        try:
            subprocess.run(['javac','-proc:none','-J-Duser.home='+str(self.root),'Ventura.java','Preview.java'],
                           cwd=self.out/'java',check=True)
        except FileNotFoundError:
            self.skipTest('No compiler in isolated PATH')

    def test_symlink(self):
        self.cli('generate','--target','gtk4')
        path=self.root/'config/gtk-4.0'
        path.mkdir(parents=True)
        (path/'gtk.css').symlink_to(self.root/'outside')
        with self.assertRaises(ValueError):
            self.cli('apply','--target','gtk4')
        self.assertFalse((self.root/'outside').exists())

    def test_stale_and_partial_install(self):
        self.cli('generate','--target','gtk4')
        args=('apply','--target','gtk4')
        reviewed=self.out/'gtk4/buttons.css'
        reviewed.write_text('stale')
        with self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):
            self.cli(*args)
        self.assertFalse(deployment.journals())
        self.cli('generate','--target','gtk4')
        atomic=deployment.atomic
        def interrupted(path,data,mode=0o600):
            if path.name=='gtk.css':
                raise OSError('interrupted')
            atomic(path,data,mode)
        with patch.object(deployment,'atomic',interrupted),self.assertRaises(OSError):
            self.cli(*args)
        self.cli('restore')
        self.assertFalse(deployment.journals())
        self.assertFalse((self.root/'config/gtk-4.0/ventura-tokyo-night/buttons.css').exists())

    def test_rounding_preserves_unrelated_keys(self):
        self.cli('generate','--target','rounding')
        state={k:json.dumps(v).encode() for k,v in config()['rounding'].items()}
        state.update({'corner-radius':b'10','outline-opacity':b'0.07'})
        original=state.copy()
        def fake(kind,key,new=None):
            self.assertEqual(kind,'rounding')
            if new is not None:
                state[key]=new
            return state[key]
        with patch.object(deployment,'settings',fake):
            args=('apply','--target','rounding')
            self.cli(*args,'--dry-run')
            self.assertEqual(state,original)
            self.cli(*args)
            self.assertEqual(state,{**original,'corner-radius':b'15'})
            self.cli('restore')
            self.assertEqual(state,original)

    def test_config_propagation(self):
        c=config()
        c['colors']['close']='#123456'
        c['geometry'].update(diameter=14,visible_gap=11)
        c['behavior'].update(symbols_on_hover=False,inactive_muted=False)
        validate(c)
        for target in ('gtk3','firefox','thunderbird'):
            files=dict(render(c,target))
            for state in ('','-inactive'):
                svg=files['assets/close'+state+'.svg']
                self.assertIn(b'#123456',svg)
                self.assertIn(b'r="7.0"',svg)
                self.assertIn(b'<path',svg)
        css=dict(render(c,'gtk4'))['buttons.css']
        self.assertIn(b'#123456',css)
        self.assertIn(b'7.0px',css)
