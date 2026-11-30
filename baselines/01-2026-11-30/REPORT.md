# PoC baseline reproduction

Run at 2026-11-30T14:38:32Z on Linux 7.0.0-43-generic.

| repository | commit |
|---|---|
| CentralInfraCore/CIC_Relay (this checkout) | 2db0cbb2898ee07163f16094340eef0f3cba355e |
| CentralInfraCore/cic-module-oracle-cloud | 6f59c5efa02f589cba5fb94655a4ab7352105d52 |
| CentralInfraCore/cic-primitive-engine | 1501043eb15921de6fdf9c7d9a15d493e5fb1531 |
| CentralInfraCore/cic-schema-registry (policy-change check, not run here) | 0f1b91367d8790199e6abe4400eb5cffce4a819b |
| CentralInfraCore/cic-schema-registry (main, measured for CICYAMLv1) | 3d493d591b8663cf53c74fa80664474581c91951 |
| CentralInfraCore/cic-primitive-forms (pin of the Forms survey, not run here) | c183e76fdbf52788b257d48f7eda2d40c011c3b3 |

Go image: golang@sha256:957952ae74dc010608717144399a59a2c6e82ea03d63be1c7ff6577c5a135f93
Evaluator binary sha256: ca18c5e0d1573286ceefba3fd960f50769d838a9d97c3d059131db1ccb79e5ba

| step | result |
|---|---|
| relay-vet-and-unit-tests | PASS |
| o1-cross-repo-producer-to-admission | PASS |
| engine-cross-repo-evaluator-boundary | PASS |
