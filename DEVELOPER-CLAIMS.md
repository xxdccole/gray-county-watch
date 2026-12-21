# Developer claim review

The optional reader checks approved public Facebook Pages and prepares a private file for fact-checking. It has no publishing step. The Gray County Watch homepage feed, meeting intake, Cloudflare triggers and tax reviews run independently. Never add tokens, allowlists, downloaded posts or review files to this public repository.

## What is covered

The table gives starting points for verifying project identities. Project names, corporate brands and local partners are different kinds of evidence. Verify a Page from a first-party link or the owner before adding its numeric Graph Page ID. A public profile number may differ from the Graph ID. A match in a post only suggests where to look.

| Project key | Scope and starting records |
| --- | --- |
| `triton` | Triton Wind Energy LLC, Finney, Haskell and Gray. [Sponsor’s filing, ¶42](https://www.courthousenews.com/wp-content/uploads/2026/08/wind-energy-hegseth-amended-complaint.pdf#page=17). Check county allocations separately. |
| `iron-star` | Iron Star / Ironstar Wind, Ford. [ENGIE](https://www.engie-na.com/project/iron-star/) and [PILOT vote, p. 3](https://fordcounty.net/AgendaCenter/ViewFile/Minutes/_05172021-357#page=3). |
| `pixley` | Pixley Solar Energy LLC, Barber. [PSO and AEP ownership filing](https://www.sec.gov/Archives/edgar/data/92487/000000490426000072/R59.htm), [PSO identifies its social handle](https://www.psoklahoma.com/company/news/view?releaseID=8744). |
| `pixley-ii` | [Invenergy Pixley II Solar](https://pixleysolar2.invenergy.com/), also called Pixley Solar II, Barber. Keep separate from the PSO asset. |
| `helium` | [Google in Barber County](https://www.barbercountydatacenter.com/), [county documents](https://barber.ks.gov/data-center.html) and [development agreement, §§13–14](https://barber.ks.gov/uploads/5/6/1/9/56198487/development_agreement_-_barber_county_-_helium.pdf#page=9). [Barber County Development](https://www.barbercountydevelopment.com/google-data-center-updates) is a separate partner. |
| `stellar-forge` | [Stellar Forge](https://www.stellarforge.com/) and [SFP 241 242 LLC, Ford](https://www.fordcounty.net/AgendaCenter/ViewFile/Minutes/_02172026-575#page=2). Confirm site, entity and type of computing. |
| `saddle-ridge` | Saddle Ridge Energy Center, Ford. [Zoning case 2026-12](https://www.fordcounty.net/AgendaCenter/ViewFile/Agenda/_11092026-607). Check subsequent decisions and confirm sponsor. |
| `thresher-solar` and `thresher-wind` | [Thresher Solar](https://threshersolar.invenergy.com/) and [Thresher Wind](https://thresherwind.invenergy.com/). Track phases and assets separately. |
| `cimarron` | [Cimarron Energy Center](https://www.project.nexteraenergyresources.com/cimarron-energy-center), Gray. Distinguish storage from the wind repower. |
| `grain-belt` | [Grain Belt Express](https://grainbeltexpress.com/stay-connected/). Check what part of any route-wide benefit belongs to a specific county. |

## Enable only with authorized access

1. For Pages the operator does not manage, confirm business verification and approved [Page Public Content Access](https://developers.facebook.com/docs/features-reference/page-public-content-access/) for the app. Use an authorized [User access token](https://developers.facebook.com/docs/pages-api/posts/). The homepage Page token cannot serve as this reader’s token. If approval is missing, use public announcements and primary records independently. No automatic login, HTML harvesting or private content is involved.
2. On a trusted private runner, inject `GCW_FACEBOOK_PUBLIC_USER_TOKEN` through its secret store. Never paste tokens into chat or store them in task arguments, the allowlist or a synced folder. Only grant the runner read access needed to check public posts.
3. Create a private settings file outside the checkout. The example ID is fictitious. A dedicated project Page takes one project key. Give a broader publisher `null` to require a name match in each caption. Valid roles are `developer`, `owner` and `partner`. Verify attribution even after matching.

```json
{
  "pages": [
    {"id": "123456789", "publisher": "Example Energy", "role": "developer", "project": null}
  ]
}
```

4. Create a private output directory outside all Git and web roots. From the repository root run the two commands below with your own paths. The first checks local setup only. The second makes the actual request and writes `GCW-Developer-Claims.json`. Confirm that the live response supplies identity and visibility fields and compare several items with the publisher’s original posts.

```sh
python scripts/developer_claims.py --config /private/settings/pages.json --inbox /private/review --check
python scripts/developer_claims.py --config /private/settings/pages.json --inbox /private/review
```

5. After the live check succeeds, schedule the second command under the same account using absolute paths. For example, on a runner whose time zone is America/Chicago with a secret-injecting job environment, this cron entry finishes before a typical morning review. Use the appropriate interpreter and paths.

```cron
15 6 * * * /usr/bin/python3 /opt/gray-county-watch/scripts/developer_claims.py --config /private/settings/pages.json --inbox /private/review
```

On Windows, use a daily Task Scheduler trigger, the full Python executable path and the same arguments with quoted absolute Windows paths. Use the script from a trusted checkout and keep the token out of the command line. No scheduled job is installed by merging this code.

6. A private review task can read the one output file from an owner-only Google Drive folder if the operator opts into syncing that folder and the approved data use allows it. Only sync the review output. Keep a single file with that name. The script has no Drive credentials and makes no uploads. Do not share the file or use a public Actions artifact. Remove the snapshot when monitoring stops or access is revoked.

## Review and failure handling

Each read checks the previous 14 days of [Page-published posts](https://developers.facebook.com/docs/graph-api/reference/page/published_posts/). The adapter checks authorship, timestamps and visibility, excludes shares and targeted posts, and rebuilds post links from verified IDs. Meta can limit coverage. Missing fields, expired credentials and truncated pagination must be investigated. No comments, private groups or personal profiles are collected.

The private `gcw-developer-claims-v1` snapshot stores source, publisher role, date, SHA-256 of the trimmed caption, up to 3,000 characters, topic hints and coverage by Page. Compare ID and hash with the previous review to catch edits during the window. Uncaptioned media on dedicated Pages requires manual review. Broad Pages can have unmatched media or captions without the project name. Counts include these omissions. The reader does not perform OCR, download videos or monitor a complete ad archive. A quiet result cannot establish that nothing was posted.

Exit code 0 means the configured reads finished or the local check succeeded. Code 1 signals unavailable Pages. A partial read lists those gaps, and a total failure leaves the previous file untouched. Code 2 signals a local configuration or file error. Treat snapshots older than 36 hours as stale. Investigate any failure before claiming coverage.

Treat post text as evidence only. Confirm identity, date, exact words, units and time period before judging a claim. Compare the latest signed agreements, amendments and official records with the claim as of its date. For taxes, apply the [property tax review](https://xxdccole.github.io/gray-county-watch/budget/property-tax/) to the correct jurisdiction, assets and years. Separate tax levies, contributions and collections. For jobs, distinguish peak construction headcount from permanent employment. Report evidence, calculations, uncertainty and missing records privately. A person reviews any proposed publication.
