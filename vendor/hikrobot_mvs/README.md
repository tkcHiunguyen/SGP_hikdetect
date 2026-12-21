# Hikrobot MVS for Windows x64

The Python bindings in MvImport come from the manufacturer's MVS Development/Samples/Python/MvImport. The native runtime in runtime/win64 comes from MVS Runtime/Win64_x64 and preserves the ThirdParty directory and GenTL producers. The bundled MvCameraControl.dll reports 4.6.1.3. The manufacturer's license notice is included.

The Python bindings use package-relative imports. The Windows loader in _runtime.py resolves the control DLL and GenTL producers against this bundle. Keep the bindings and runtime together when updating from a Hikrobot release.

Windows device drivers are installed separately when required by the camera transport.
