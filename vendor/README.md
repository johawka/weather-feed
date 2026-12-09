# Waveshare driver attribution

`waveshare_epd/epd3in6e.py` is an unmodified file from the official
[3.6-inch E6 demo archive](https://files.waveshare.com/wiki/3.6inch_e-Paper_HAT%2B_E/3.6inch_e-Paper_E.zip),
downloaded December 7, 2026. Its upstream MIT notice is retained. It uses the
existing `epdconfig.py` Raspberry Pi SPI/GPIO interface. SHA-256:
`28f0851dd66c366c91f7a42ff2b57a5591e73f0302ced88d49fa00be459a30cc`.
Busy waits are bounded to 60 seconds in the application's subclass; the
vendored driver itself is unchanged.

`waveshare_epd/__init__.py`, `epdconfig.py`, and `epd2in13_V4.py` are unmodified files downloaded from Waveshare's official e-Paper repository on November 21, 2026:

https://github.com/waveshareteam/e-Paper/tree/master/RaspberryPi_JetsonNano/python/lib/waveshare_epd

The driver files contain their upstream MIT permission notices. Keep those notices with redistributed copies. The following hashes identify the exact copies tested on the Pi:

```text
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  waveshare_epd/__init__.py
9f5df7236029898f06426dfd61b3a4361c3cfafad3835d1db28ffcd377a3a00c  waveshare_epd/epd2in13_V4.py
e53e361f5061b3a62ca143001e20afc530593035556addd57ecd4dbf815ec9f3  waveshare_epd/epdconfig.py
```
