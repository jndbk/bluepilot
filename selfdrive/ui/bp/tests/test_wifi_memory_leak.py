"""Regression tests for the selfdrive.ui.ui WiFi callback queue memory leak."""
import threading
from jeepney.low_level import MessageType

from openpilot.selfdrive.ui.bp.lib import wifi_favorite
from openpilot.system.ui.lib.wifi_manager import WifiManager, WifiState


def _make_wm(mocker, active: bool = False) -> WifiManager:
  mocker.patch.object(WifiManager, '_initialize')
  wm = WifiManager.__new__(WifiManager)
  wm._exit = True
  wm._active = active
  wm._wifi_device = '/org/freedesktop/NetworkManager/Devices/1'
  wm._tethering_ssid = 'weedle-test'
  wm._connections = {}
  wm._networks = []
  wm._wifi_state = WifiState()
  wm._callback_queue = []
  wm._networks_updated = []
  wm._scan_lock = threading.Lock()
  wm._update_active_connection_info = mocker.MagicMock()

  wifi_props_reply = mocker.MagicMock()
  wifi_props_reply.header.message_type = MessageType.method_return
  wifi_props_reply.body = [{'AccessPoints': ('ao', ['/ap/1'])}]

  ap_props_reply = mocker.MagicMock()
  ap_props_reply.header.message_type = MessageType.method_return
  ap_props_reply.body = [{
    'Ssid': ('ay', b'HomeWiFi'),
    'HwAddress': ('s', 'AA:BB:CC:DD:EE:FF'),
    'Strength': ('y', 80),
    'Flags': ('u', 1),
    'WpaFlags': ('u', 0),
    'RsnFlags': ('u', 0x100),
    'Frequency': ('u', 5180),
  }]

  wm._router_main = mocker.MagicMock()
  wm._router_main.send_and_get_reply.side_effect = lambda msg: (
    wifi_props_reply if msg.header.fields.get(1) == wm._wifi_device else ap_props_reply
  )
  return wm


def test_update_networks_force_when_inactive_does_not_leak_callbacks(mocker):
  wm = _make_wm(mocker, active=False)
  cb = mocker.MagicMock()
  wm.add_callbacks(networks_updated=cb)

  for _ in range(10):
    wm._update_networks(block=True, force=True)

  assert len(wm._networks) == 1
  assert wm._networks[0].ssid == 'HomeWiFi'
  assert wm._callback_queue == []
  cb.assert_not_called()


def test_update_networks_when_active_enqueues_callbacks(mocker):
  wm = _make_wm(mocker, active=True)
  seen = []
  wm.add_callbacks(networks_updated=lambda nets: seen.append([n.ssid for n in nets]))

  wm._update_networks(block=True)

  assert len(wm._callback_queue) == 1
  wm.process_callbacks()
  assert seen == [['HomeWiFi']]
  assert wm._callback_queue == []


def test_callback_queue_is_bounded(mocker):
  wm = _make_wm(mocker, active=True)
  seen = []
  for i in range(200):
    wm._enqueue_callbacks([seen.append], i)

  assert len(wm._callback_queue) == 64
  wm.process_callbacks()
  assert seen == list(range(200 - 64, 200))


def test_wifi_favorite_manager_singleton_guard(mocker):
  started = threading.Event()
  release = threading.Event()

  def fake_run(self):
    started.set()
    release.wait(timeout=5)

  mocker.patch.object(wifi_favorite.WifiFavoriteManager, '_run', fake_run)
  wifi_favorite._active_instance = None

  wm1 = mocker.MagicMock()
  wm2 = mocker.MagicMock()
  fm1 = wifi_favorite.WifiFavoriteManager(wm1)
  fm2 = wifi_favorite.WifiFavoriteManager(wm2)

  try:
    fm1.start()
    assert started.wait(timeout=2)
    fm2.start()

    assert fm1._thread.is_alive()
    assert not fm2._thread.is_alive()
  finally:
    release.set()
    fm1.stop()
    fm2.stop()

  assert wifi_favorite._active_instance is None


def test_wifi_favorite_skips_scan_when_already_connected(mocker):
  wm = mocker.MagicMock()
  wm._router_main = mocker.MagicMock()
  wm._connections = {'HomeWiFi': '/conn/1'}
  wm._get_active_connections.return_value = ['/active/1']

  type_reply = mocker.MagicMock(body=[('s', '802-11-wireless')])
  spec_reply = mocker.MagicMock(body=[('o', '/ap/1')])
  ssid_reply = mocker.MagicMock(body=[('ay', b'HomeWiFi')])
  wm._router_main.send_and_get_reply.side_effect = [type_reply, spec_reply, ssid_reply]

  mock_params = mocker.MagicMock()
  mock_params.get.return_value = 'HomeWiFi'
  mocker.patch.object(wifi_favorite, 'Params', return_value=mock_params)
  mocker.patch.object(wifi_favorite, 'INITIAL_CHECK_DELAY', 0.0)
  mocker.patch.object(wifi_favorite, 'FAVORITE_CHECK_PERIOD_SECONDS', 0.0)

  fm = wifi_favorite.WifiFavoriteManager(wm)

  # Stop loop right after first iteration checks active connection
  orig_get_active = wm._get_active_connections
  def get_active_and_stop():
    fm._exit = True
    return orig_get_active()
  wm._get_active_connections.side_effect = get_active_and_stop

  fm._run()

  wm._request_scan.assert_not_called()
  wm._update_networks.assert_not_called()
