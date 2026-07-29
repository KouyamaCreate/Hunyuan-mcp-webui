# Rights and licenses

## Project identity

The project display name, local folder name, and GitHub repository slug are
**Hunyuan-mcp-webui**.

This repository is an independent integration project. It is not affiliated
with, sponsored by, endorsed by, or operated by Tencent.

## Tencent Hunyuan materials

The upstream Hunyuan3D sources and any files modified from them remain under
the original licenses and notices:

- [LICENSE](LICENSE)
- [Notice.txt](Notice.txt)
- [hy3dshape/LICENSE](hy3dshape/LICENSE)
- [hy3dshape/NOTICE](hy3dshape/NOTICE)
- [hy3dpaint/LICENSE](hy3dpaint/LICENSE)
- [LICENSE-HUNYUAN3D-2.0](LICENSE-HUNYUAN3D-2.0)
- [NOTICE-HUNYUAN3D-2.0](NOTICE-HUNYUAN3D-2.0)
- [components/shape_worker/hy3dgen/UPSTREAM.md](components/shape_worker/hy3dgen/UPSTREAM.md)
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

Those files are intentionally preserved. Modified upstream files contain a
prominent `Hunyuan-mcp-webui` modification notice. The Tencent license has
territorial, use, distribution, attribution, trademark, and acceptable-use
conditions; this project does not waive or reinterpret them. Review the full
license before distributing or operating the model, especially as a hosted
service.

The Hunyuan3D-2mv compatibility runtime under
`components/shape_worker/hy3dgen/shapegen` is vendored from Hunyuan3D-2.0,
not Hunyuan3D-2.1. Its separate 2.0 license and notice above therefore apply.

The web UI uses these model repositories at runtime and does not redistribute
their weights:

- Hunyuan3D-2.1: <https://huggingface.co/tencent/Hunyuan3D-2.1>
- Hunyuan3D-2mv: <https://huggingface.co/tencent/Hunyuan3D-2mv>
- HunyuanDiT: <https://huggingface.co/Tencent-Hunyuan/HunyuanDiT-v1.1-Diffusers-Distilled>

Each model repository's own license and model card apply to its downloaded
weights. The HunyuanDiT adapter in `hy3dgen/text2image.py` is an integration
adaptation and is not a relicensing of the model or its upstream materials.

## Original integration additions

The original MCP/Web UI integration code and documentation are offered under
[LICENSE-MCP-WEBUI](LICENSE-MCP-WEBUI), unless a file says otherwise:

- `codex_app_server_client.py`
- `mcp_server.py`
- `web_ui.py`
- `web/`
- `hy3dgen/` integration code
- `run_web_ui.sh`
- `run_mcp_server.sh`
- `setup_macos.sh`
- `run_shape_macos.sh`
- `hy3dshape/macos_shape_demo.py`
- `docs/`
- `session.md`

Third-party Python packages, browser libraries, sample assets, and inherited
source files remain subject to their own licenses. No model weights, API keys,
Codex credentials, or generated job data are included in this repository.

## Public-repository caution

This notice is a practical rights map, not legal advice. A public GitHub
repository is globally accessible, while the Tencent Hunyuan licenses included
above contain territorial restrictions. Public publication should therefore be
treated as conditional on the publisher's own legal review and compliance with
those licenses. The UI prominently identifies the actual project provider and
does not imply Tencent endorsement.
