import unittest
from firmware_library import usb_catalog_files, usb_console_board


class UsbCatalogBrowser(unittest.TestCase):
    def test_role_board_release_filters_without_any_device(self):
        rep = dict(role=1,board=1,format=".mcfw",name="rep")
        comp = dict(role=2,board=1,format=".mcfw",name="comp")
        delta = dict(role=1,board=1,format=".mcfd",name="delta")
        other = dict(role=1,board=2,format=".mcfw",name="V3")
        test = dict(role=1,board=1,format=".mcfw",name="test")
        index = {"versions":[{"prerelease":False,"assets":[rep,comp,delta,other]},
                             {"prerelease":True,"assets":[test]}]}
        self.assertEqual(usb_catalog_files(index,1,1,False),[rep])
        self.assertEqual(usb_catalog_files(index,1,2,False),[comp])
        self.assertEqual(usb_catalog_files(index,1,1,True),[test])
        self.assertEqual(usb_catalog_files(index,0,1,False),[rep,other])
        self.assertEqual([a["name"] for a in usb_catalog_files(index,1,0,False)],["rep","comp"])

    def test_detected_name_is_only_a_model_default(self):
        self.assertEqual(usb_console_board("Heltec V4.3 OLED"),1)
        self.assertEqual(usb_console_board("USB JTAG/serial debug unit"),0)
        self.assertEqual(usb_console_board("ESP32-S3"),0)
