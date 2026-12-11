# WorldForge Licensing — read before hosting publicly

## Two different licenses, kept separate

| Part | License |
|---|---|
| POKÉBIO core (backend, frontend, simulation, local provider) | MIT (see `LICENSE`) |
| HunyuanWorld-1.0 model + its outputs | **Tencent HunyuanWorld-1.0 Community License** |

WorldForge is deliberately isolated behind the provider interface
(`backend/app/worldforge/generator.py`): the HunyuanWorld model can be
substituted with another world-generation engine without changing the
frontend, the simulation engine, or the world-management architecture.
The MIT-licensed core never contains HunyuanWorld weights or code.

## What the Tencent HunyuanWorld-1.0 Community License actually says

This is a summary for engineering planning, not legal advice. Read the
full license text in the upstream repository (Tencent/HunyuanWorld-1.0)
before any public deployment.

- **Not MIT/Apache.** It is a community license with its own terms; do not
  describe HunyuanWorld-1.0 as MIT- or Apache-licensed anywhere.
- **Geographical exclusion.** The license excludes the European Union,
  the United Kingdom, and South Korea. Do not offer a HunyuanWorld-powered
  hosted service in those jurisdictions under this license.
- **Commercial licensing threshold.** A commercial licence is required when
  the specified monthly-active-user threshold exceeds one million (1M MAU).
  Track MAU for any hosted WorldForge service and seek a commercial licence
  before crossing it.
- **Distribution notices.** Certain distributions require the license and
  accompanying notices to be included.
- **Hosted services.** A hosted service must clearly identify its actual
  provider and state that Tencent does not endorse or sponsor the service.
  POKÉBIO's hosted WorldForge deployments must carry that identification.
- **Outputs.** Model outputs and model works cannot be used to improve
  unrelated AI models. Do not feed generated worlds (or their panoramas)
  into training pipelines for other models.
- **Model works.** Generated worlds are model works under the license;
  their use and redistribution follow the license's terms, not POKÉBIO's MIT.

## Newer HunyuanWorld versions

Tencent's repository also references HunyuanWorld-1.5 / WorldPlay,
HunyuanWorld-1.1 / WorldMirror, HunyuanWorld-Voyager and HY-World-2.0.
Each has its own license terms. WorldForge is built against HunyuanWorld-1.0
as specified, and the provider interface permits evaluating newer versions
without rewriting world management — but a version change requires a fresh
license review first.

## Compliance checklist for a hosted deployment

- [ ] Full Tencent HunyuanWorld-1.0 Community License text shipped with the service
- [ ] Hosted-service page identifies the actual provider and states Tencent
      does not endorse or sponsor the service
- [ ] EU / UK / South Korea excluded from the HunyuanWorld-powered service
- [ ] MAU tracked; commercial licence sought before 1M MAU
- [ ] Generated outputs are not used to train unrelated AI models
- [ ] Manual-upload and local-provider worlds are labelled as not
      HunyuanWorld-generated, so their (MIT / user) terms are not confused
      with the Community License
