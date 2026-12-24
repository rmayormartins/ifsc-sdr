#!/usr/bin/env python3
"""Monta o index.html final: template + driver webrtlsdr (Apache 2.0) embutido."""
import os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
tpl = open(os.path.join(here, 'index.template.html'), encoding='utf-8').read()
lib = open(os.path.join(here, 'webrtlsdr.js'), encoding='utf-8').read().strip()
out = tpl.replace('/*__WEBRTL__*/', lib)
dst = os.path.join(here, '..', 'index.html')
open(dst, 'w', encoding='utf-8').write(out)
bad = [c for c in (chr(0x2014), chr(0x2013)) if c in out]
print('index.html: %d bytes%s' % (len(out.encode('utf-8')), (' AVISO: travessao encontrado ' + repr(bad)) if bad else ''))
