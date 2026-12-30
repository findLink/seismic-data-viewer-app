"""Shared product identity; storage identifiers stay stable across the rename."""
VERSION = '1.0.3'
NAME_ZH = '地震数据查看器'
NAME_EN = 'Seismic Data Viewer'
SLUG = 'Seismic-Data-Viewer'
MAC_APP_NAME = NAME_ZH + '.app'
EXECUTABLE = NAME_EN


def display_name(language):
    return NAME_ZH if language == 'zh' else NAME_EN
