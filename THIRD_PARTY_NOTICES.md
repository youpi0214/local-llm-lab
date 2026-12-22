# Third-party notices

Local LLM Lab contributors license their original code, documentation,
prompts and configuration templates under the [Apache License 2.0](LICENSE).
See [NOTICE](NOTICE) for project attribution.

## Separately distributed components

The toolkit refers to the following projects and artifacts. They are
obtained separately and retain their own licenses and notices. Check the
terms for the exact version, image digest or model revision you use.

| Component | Where to check |
|---|---|
| [Basalt](https://github.com/jesdga95/basalt) and [Qwen4-35B-A3B-Basalt](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt) | [Reference asset URLs and checksums](configs/assets.json). Review the engine, model conversion and original model terms separately. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp), [MLX LM](https://github.com/ml-explore/mlx-lm) and Qwen model variants | [Selection profiles](configs/selection.json) record source revisions and model license metadata. A model entry does not determine the engine license. |
| [OpenCode CLI](https://www.npmjs.com/package/@opencode/cli), [OpenCode plugin SDK](https://www.npmjs.com/package/@opencode/plugin) and [Zed](https://github.com/zed-industries/zed) | Check the installed client and SDK distributions used with the [OpenCode module](modules/opencode/README.md). |
| [Open WebUI](https://github.com/open-webui/open-webui) and [SearXNG](https://github.com/searxng/searxng) | Review the image contents and upstream notices for the pinned [WebUI](services/basalt-local-ui.container) and [search](services/basalt-search.container) images. |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), [HTTPX](https://github.com/encode/httpx), [Playwright MCP](https://github.com/microsoft/playwright-mcp) and [Context7](https://github.com/upstash/context7) | See the [optional tool installer](scripts/setup-tools.py) and [search integration](scripts/search_mcp.py) for package references. Review any browser distribution separately. |
| [GitHub CLI](https://github.com/cli/cli) and development tools | See the [optional agent tools](docs/agent-tools.md) and [CI workflow](.github/workflows/tests.yml) for the tools and actions used. |

The repository includes setup instructions, integration code and reference
measurements. Its source release does not include the referenced engine
binaries, model weights or container images.

## Redistributing a customized installation

If you package additional software, images, model files or converted weights,
check their redistribution terms and include any required licenses, source
offers and attributions in your distribution. Review transitive dependencies
as well. This list describes the toolkit's integrations and does not inventory
the contents of a user's machine.
