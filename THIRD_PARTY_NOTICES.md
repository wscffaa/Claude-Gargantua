# Third-party notices

The [MIT license](LICENSE) covers the project software and accompanying documentation. Retain the copyright and permission notice when copying substantial portions. The following material has separate sources or terms.

## Community text

The [Code of Conduct](CODE_OF_CONDUCT.md) adapts the [Contributor Covenant 2.1](https://www.contributor-covenant.org/version/2/1/code_of_conduct/) by the Contributor Covenant contributors. See the [upstream license](https://github.com/EthicalSource/contributor_covenant/blob/2.1/LICENSE.md) and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The attribution section lists the changes.

[CHANGELOG.md](CHANGELOG.md) follows the Keep a Changelog and Semantic Versioning conventions.

## External software

The repository supplies integration code, configuration examples and documentation. The applications and engines below are obtained separately and remain subject to their own licenses and terms.

- **macOS** — [Clash Party](https://github.com/mihomo-party-org/clash-party), [FlClash](https://github.com/concord-net/FlClash) and [LuLu](https://github.com/objective-see/LuLu) are GPL-3.0 projects. The FlClash setup uses [mihomo](https://github.com/MetaCubeX/mihomo). The [test workflow](.github/workflows/test-skill.yml) downloads a pinned engine for CI.
- **iPhone** — the [Shadowrocket example](skills/claude-ip-shield/references/iphone-shadowrocket.md) includes a rule template. Obtain the app separately.
- **Windows** — the [community CLI example](examples/windows-cli/README.md) includes source and scripts for use with [sing-box](https://github.com/SagerNet/sing-box).
- Claude applications and the optional Chrome browser are external products. Product names and marks identify the integrations and imply no endorsement.

## Images included in the repository

- [Architecture diagrams](.github/assets/architecture-light.svg) and their dark and Chinese variants use inline SVG shapes and text to illustrate this project’s audit. They embed no fonts, client logos or remote assets.
- The [static audit frame](.github/assets/audit-demo.png) comes from the bundled [terminal animation](.github/assets/audit-demo.gif). It shows an earlier example with an unverified check.
- Other [bundled visuals](.github/assets/) include the wordmark, banner, client and PAC diagrams, route menu images and an exit-check screenshot. The [plugin icon](.claude-plugin/icon.png) and [social preview](.github/social-preview.png) are also stored here.

The repository does not document separate creator credits or redistribution permissions for all existing artwork, recordings and screenshots. Check the source and applicable rights before reusing those assets, including third-party interfaces and marks shown in them.
