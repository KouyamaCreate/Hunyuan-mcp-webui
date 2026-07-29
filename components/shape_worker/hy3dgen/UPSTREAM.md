# Upstream provenance

`shapegen/` is vendored from Tencent's official `Tencent-Hunyuan/Hunyuan3D-2`
repository at revision `f8db63096c8282cb27354314d896feba5ba6ff8a`.

It is included because the `tencent/Hunyuan3D-2mv` checkpoint references the
legacy `hy3dgen.shapegen.*` module namespace rather than Hunyuan3D-2.1's
`hy3dshape` namespace. The original copyright and Tencent Hunyuan license
headers are retained in the source files. See this project's `LICENSE` and
`NOTICE` for distribution terms and third-party attribution.
