"""Modular M3E-GNOME Shell compiler package.

Splits upstream verification, palette mapping, compatibility patches,
CSS compilation, and extension packaging into cohesive modules.
"""
from .extensions import SEMANTIC_ACCENTS_JS, render_m3e_extension
from .palette import build_m3e_color_map, render_template, shell_palette
from .patches import patch_m3e_motion_menus, patch_status_bar_battery
from .shell_css import compile_m3e_extensions_css, compile_m3e_shell_css
from .upstream import (
    EXCLUDED_PARTS,
    M3E_EXT_COMMIT,
    M3E_EXT_REPO,
    M3E_EXT_TEMPLATE,
    M3E_EXT_UUIDS,
    M3E_GNOME_COMMIT,
    M3E_REFS,
    M3E_SHELL_DIR,
    require_ext_src,
    verify_upstream_repo,
)

__all__ = [
    'EXCLUDED_PARTS',
    'M3E_EXT_COMMIT',
    'M3E_EXT_REPO',
    'M3E_EXT_TEMPLATE',
    'M3E_EXT_UUIDS',
    'M3E_GNOME_COMMIT',
    'M3E_REFS',
    'M3E_SHELL_DIR',
    'SEMANTIC_ACCENTS_JS',
    'build_m3e_color_map',
    'compile_m3e_extensions_css',
    'compile_m3e_shell_css',
    'patch_m3e_motion_menus',
    'patch_status_bar_battery',
    'render_m3e_extension',
    'render_template',
    'require_ext_src',
    'shell_palette',
    'verify_upstream_repo',
]
