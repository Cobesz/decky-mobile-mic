# Third-party notices and distribution boundaries

The [MIT License](LICENSE) applies to the original Decky Mobile Mic wrapper, copyright Cobesz. It does not relicense any third-party components. Those components retain their original terms and copyright notices.

| Component | Use and terms |
| --- | --- |
| Decky plugin template, `b75c4e98065dd05e8edf29b38c5b8766bdf1687d` | Build and TypeScript configuration derived from the [template](https://github.com/SteamDeckHomebrew/decky-plugin-template/tree/b75c4e98065dd05e8edf29b38c5b8766bdf1687d), under [BSD-3-Clause](licenses/decky-template-BSD-3-Clause.txt). |
| Decky Loader API `1.1.3` | Compiled into the frontend. [LGPL 2.1 text](licenses/decky-api-LGPL-2.1.txt). The ZIP ships SteamDeckHomebrew's exact pinned source and build files at `vendor/decky-api/`, plus wrapper build inputs and a [relinking procedure](docs/ALPHA.md#source-and-relinking-the-frontend). You may modify and reverse engineer the combined frontend to debug your modifications. |
| `qrcode.react` `4.2.0` and Project Nayuki QR Code generator | Compiled into the frontend. [ISC](licenses/qrcode-react-ISC.txt) and [MIT](licenses/nayuki-qrcodegen-MIT.txt) respectively. |
| `react-icons` `5.3.0` and Font Awesome 5 microphone icon | Compiled into the frontend. [React Icons notice](licenses/react-icons-MIT.txt) and [Font Awesome notice](licenses/font-awesome-5.txt), with CC BY 4.0 for the SVG icon. |
| MicYou `v2.2.3`, `4bd5d9f31baf4eba2c66fcfc8036304069dcf1de` | Separately obtained from its official Linux AppImage and launched by the wrapper; no MicYou executable or AppImage is distributed in the alpha ZIP. The exact upstream [license](https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/LICENSE) (copied into the ZIP as `licenses/micyou-v2.2.3.txt` for reference) says GPLv3 with the MicYou Plugin Exception 1.0. The exception is not blanket redistribution clearance. |
| MicYou payload resources | Obtained directly from upstream and not conveyed in the alpha ZIP. The upstream payload includes PureVox, AEC7 and SteamAudio notices, and the CLI embeds Web code, Alpine.js and model files. Full native source and notice obligations remain to be resolved before any separate public distribution of those bytes. |

Do not treat the historical kit, personal assembly or private developer ZIP as public deliverables. This inventory does not replace complete notices required for any future native distribution or resolve its Corresponding Source obligations. See [Releases](docs/RELEASING.md).
