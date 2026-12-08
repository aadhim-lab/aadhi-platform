# AADHI Browser signed iPhone preview

The **AADHI signed iPhone preview** workflow exports `AADHI-Browser.ipa` for
registered test devices. Configure these GitHub Actions secrets before running
the workflow from `main`.

| Secret | Value |
| --- | --- |
| `AADHI_IOS_CERTIFICATE_BASE64` | Base64-encoded Apple Distribution PKCS#12 certificate and private key |
| `AADHI_IOS_CERTIFICATE_PASSWORD` | PKCS#12 export password |
| `AADHI_IOS_PROFILE_BASE64` | Base64-encoded ad hoc profile for `io.aadhi.browser` and the test iPhones |

Use an Apple Distribution certificate included in the profile. Download the
`aadhi-browser-ios-release-testing` artifact from the successful run and install
the IPA on a device registered in that profile.
