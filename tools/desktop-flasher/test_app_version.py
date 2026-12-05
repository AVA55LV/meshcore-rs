import unittest
from firmware_catalog import select_app_version

class VersionTest(unittest.TestCase):
    def test_numeric_public_stable_release_only(self):
        def row(tag, draft=False, prerelease=False):
            return dict(tag_name=tag,draft=draft,prerelease=prerelease,html_url="https://invalid.example")
        rows=[row("ota-app-v1.9.9"),row("ota-app-v1.10.0"),row("ota-app-v99.0.0",draft=True),
              row("ota-app-v98.0.0",prerelease=True),row("v99.0.0"),row("ota-app-v2.0.0-rc.1")]
        data=select_app_version(rows,"1.9.9")
        self.assertEqual((data["published"],data["relation"]),("1.10.0","newer"))
        self.assertEqual(data["url"],"https://github.com/AVA55LV/meshcore-rs/releases/tag/ota-app-v1.10.0")
        self.assertEqual(select_app_version(rows,"1.10.0")["relation"],"current")
        self.assertEqual(select_app_version(rows,"1.11.0")["relation"],"installed_newer")
        with self.assertRaises(ValueError):
            select_app_version(rows[2:])
