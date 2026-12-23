# Peach Surge

Public rule sets for Surge. Choose the policy in the consuming profile. Keep
private domains, device settings, subscription links and credentials outside
this repository.

| File in `Rules/` | Use |
| --- | --- |
| `OpenAI-Voice.list` | Public IPv4 addresses for [ChatGPT Voice](https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps), with `no-resolve` |
| `Apple-VOD.list` | Exact video hosts. Place this set before Apple-TV. |
| `Apple-TV.list` | Broader Apple domain rules, including the `tv.apple.com` suffix |
| `AI.list`, `Direct.list`, `Proxy.list` | Optional public additions, initially empty |

The playback DNS script is maintained separately. A change to video hosts
also requires checking its allowlist and the profile’s DNS mappings.

## Voice updates

The workflow checks the [official feed](https://openai.com/chatgpt-voice.json)
daily at 01:17 UTC or by manual dispatch on the default branch. It needs write
access to repository contents and commits only the generated list. GitHub may
[disable scheduled runs in inactive public repositories](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows).

Run `python3 -B -m unittest -v` for offline checks. Run
`python3 -B update_voice.py` for one refresh. Python 3.11+ suffices.
The list records the upstream creation time. Failed downloads, invalid or
empty input, duplicates, nonpublic or non-/32 prefixes, older versions,
conflicting timestamps and changes above 20% (additions plus removals,
relative to the previous count) stop the update. Review unexpected changes
against the official source before replacing a baseline.
