"""Create a Finder drag-to-Applications image without GUI automation.

Run in the separate MIT-licensed dmg-tools environment, never in the frozen app.
"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.viewer_brand import MAC_APP_NAME, NAME_ZH


def build(app, output):
    import dmgbuild
    assets = ROOT/'release/assets'
    settings = {
        'files': [(str(app), MAC_APP_NAME)],
        'symlinks': {'Applications': '/Applications'},
        'format': 'UDZO', 'filesystem': 'HFS+',
        'icon': str(assets/'app-icon.icns'),
        'background': str(assets/'dmg-background.png'),
        'window_rect': ((140, 180), (700, 440)),
        'default_view': 'icon-view', 'include_icon_view_settings': True,
        'show_toolbar': False, 'show_sidebar': False,
        'show_status_bar': False, 'show_tab_view': False, 'show_pathbar': False,
        'icon_size': 128, 'text_size': 14, 'label_pos': 'bottom',
        'arrange_by': None, 'show_icon_preview': False,
        # App extensions are hidden by Finder automatically. SetFile -a E would
        # add FinderInfo to the signed bundle and break strict verification.
        'icon_locations': {MAC_APP_NAME: (180, 219), 'Applications': (520, 219)},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    dmgbuild.build_dmg(str(output), NAME_ZH, settings=settings)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build(args.app, args.output)
