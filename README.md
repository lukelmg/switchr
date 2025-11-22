# switchr

gui to let you view a capture card/webcam input specifically built to play nintendo switch games in a window on my pc

![Switchr](readme_image.png)

## Features
- video from capture card gets passed through into the window
- select which input you want if you have multiple sources
- show FPS option on the capture card for debugging purposes
- set specific input as default

## build

build a windows .exe

```bash
python -m PyInstaller ^
  --noconfirm ^
  --onefile ^
  --noconsole ^
  --name switchr ^
  --icon icon.ico ^
  --add-data "icon.png;." ^
  --add-binary "C:\Users\USER\anaconda3\Library\bin\ffi.dll;." ^
  --add-binary "C:\Users\USER\anaconda3\Library\bin\libssl-3-x64.dll;." ^
  --hidden-import=ctypes ^
  --hidden-import=_ctypes ^
  main.py
```