#!/usr/bin/env python3
"""Restore the saved F-150 cruise profile while the device is offroad."""

from cereal import car, custom
from openpilot.common.params import Params


PROFILE = {
  "AlphaLongitudinalEnabled": False,
  "IntelligentCruiseButtonManagement": True,
  "SmartCruiseControlMap": True,
  "SmartCruiseControlVision": None,
  "SpeedLimitPolicy": 3,  # Map data priority
  "SpeedLimitOffsetType": 2,  # Percentage
  "SpeedLimitValueOffset": 9,
  "SpeedLimitMode": 3,  # Assist
}


def main() -> None:
  params = Params()
  if not params.get_bool("IsOffroad") or params.get_bool("IsOnroad"):
    raise SystemExit("Restore this profile while the device is offroad.")

  car_params = params.get("CarParamsPersistent")
  sunny_params = params.get("CarParamsSPPersistent")
  if not car_params or not sunny_params:
    raise SystemExit("Saved vehicle configuration is missing.")

  with car.CarParams.from_bytes(car_params) as cp:
    if cp.carFingerprint != "FORD_F_150_MK14" or not cp.pcmCruise:
      raise SystemExit("This profile requires an F-150 configured for factory cruise.")

  with custom.CarParamsSP.from_bytes(sunny_params) as cp_sp:
    if not cp_sp.intelligentCruiseButtonManagementAvailable:
      raise SystemExit("ICBM is unavailable for the saved vehicle configuration.")

  for key, value in PROFILE.items():
    if params.get(key) == value:
      continue
    if value is None:
      params.remove(key)
    else:
      params.put(key, value, block=True)

  for key, value in PROFILE.items():
    if params.get(key) != value:
      raise SystemExit(f"Could not verify {key} after restoring the profile.")
  print("F-150 cruise profile verified. ICBM initializes at the next drive start.")


if __name__ == "__main__":
  main()
