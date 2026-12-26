# みんアプ・Girls・工房の一時休止と再開

2026-12-26 JST に AWS の公開を停止した。対象は [休止設定](../infra/service-pause.json) のアカウント、us-west-2、dev。配信中のクライアントが参照する環境の名前が dev である。休止中はこのファイルの `paused` を true に保つ。

## 停止した入口

| 対象 | 経路と共有範囲 | 停止・再開する設定 | 11月の月額目安（USD） |
| --- | --- | --- | --- |
| みんアプ Directory | Web の portal-config.json、iOS ビルド、モバイルの接続先。登録先は下の1件のみ | minapp-directory-dev-api の DisableExecuteApiEndpoint を true → 再開時 false | Count のデータ点なし |
| みんアプ テナント | Web、モバイル、認証、作品の登録・取得。Directory の登録 URL と一致 | minapp-dev-api の同フラグ | Count のデータ点なし |
| Girls | Girls アプリと Web の girls-config.json、規約・プライバシー本文の取得元 | minapp-hosted-dev-api の同フラグ | 546件、約 $0.00055 |
| 工房 | 工房モバイル専用 Hosted。Girls とコードを共有し、state とデータは独立 | minapp-kobo-hosted-dev-api の同フラグ | 900件、約 $0.00090 |
| Web | minapp.cloxs.jp と portal.cloxs.jp の共通配信。規約とプライバシーも休止 | CloudFront の Enabled を false → 再開時 true | アカウント全体の CloudFront が $0.000056 |
| 手動配布 | iOS TestFlight、iOS Girls TestFlight、iOS Kobo TestFlight、旧 Apply group settings UI patch | Actions の状態を disabled_manually に変更。再開時は必要なものだけ有効化 | 実行分に依存 |

4 API とも HTTP、既定ステージのみ、自動反映あり。us-west-2 にカスタムドメインはない。4件の設定とデプロイ完了を確認した。休止前に 200 だった登録テナント照会、テナント情報、Girls と工房の health がすべて 404 に変化した。CloudFront は Enabled=false、Deployed。両ドメインと配信固有名で配信停止を確認した。休止画面は表示されない。

モバイルは apps/mobile/lib の main.dart、main_girls.dart、main_kobo.dart が入口。3つの既定 Google Drive 設定の取得結果を実 API と照合済み。端末内の保存済み作品、組み込み機能、キャッシュは利用できる場合がある。発行済みの署名付き URL は期限まで利用され得る。ストア掲載、既配布バイナリ、開発者登録、Drive の設定は維持する。

## 維持するものと費用

| リソース | 保全・再開時の扱い | 休止中の月額目安（USD） |
| --- | --- | --- |
| Lambda 12関数とエイリアス、IAM | Directory 1、テナント 5、Girls 3、工房 3。常時確保した実行環境と関数 URL は各0件。API の再開で呼び出しを再開 | 実行がなければ従量料金ほぼ $0。11月の呼び出しは Girls 546回、工房 900回 |
| DynamoDB 8表 | テナント・Directory 各1、Girls・工房 各3。全表オンデマンド。主要6表の PITR は各35日。濫用制御用2表は PITR なし | 読み書き停止後はデータと PITR が中心。11月の同リージョン全体の PITR は約 $0.00008 |
| S3 10バケット | 3環境の uploads / published 各2、Web 1、Terraform state 3。全件でバージョニングとパブリックアクセスブロックを確認。ライフサイクル削除設定なし | 全バージョン合計約 0.15 GiB。標準保管で約 $0.004、操作と転送は別途 |
| Cognito 3プール | ユーザー、クライアント、認証設定を維持。再開時は同じプールで再ログイン | アカウント全体の11月利用料 $0。直接認証などの利用に依存 |
| CloudWatch Logs | 対象12ロググループの既存保持期間は30日。既存のログは順次期限切れ | 合計 1 MiB 未満。保管料は月 $0.001 未満の規模 |
| Route 53、証明書、ドメイン | cloxs.jp を他用途と共有。DNS レコード、ACM 証明書と検証レコードを維持。再開時に有効期限を確認 | 11月はアカウント全体で2ゾーン $1 + クエリ約 $0.014。ドメイン更新料、Apple / Google の費用は別契約で金額未確認 |

2026年11月の Cost Explorer の Usage はアカウント全体で $2.12492、Credit でほぼ全額相殺。原価配賦タグがなく、同居サービスの費用を含む。アカウント全体の Secrets Manager 約 $0.80、ECR 約 $0.105 を3サービスの削減に計上していない。

対象 API の CloudWatch Count 合計1,446件と同リージョンの請求単価（1,488件で $0.001488）から、平常時の HTTP API 分は約 $0.00145/月。Lambda、DB、転送の負荷も減る。11月並みの利用なら月 $0.01 未満の削減を見込み、クレジット適用中の支払差はほぼ $0。保管・バックアップは合計で月 $0.01 未満の規模に共有費と更新料が加わる。アクセス量、リクエストサイズ、旧バージョン数、無料枠で変動する。

料金表は [HTTP API](https://aws.amazon.com/api-gateway/pricing/)、[Lambda](https://aws.amazon.com/lambda/pricing/)、[S3](https://aws.amazon.com/s3/pricing/)、[DynamoDB](https://aws.amazon.com/dynamodb/pricing/on-demand/)、[Route 53](https://aws.amazon.com/route53/pricing/) を参照。

## 休止中の運用

- GitHub の main への push と PR は検証用 CI のみ。ストア素材生成は手動。対象の EventBridge ルール、Scheduler、Lambda イベントソースマッピング、CodePipeline と定期デプロイは us-west-2 の調査範囲で該当なし。旧 UI パッチは main のツリーに存在しない。
- AWS の公開フラグだけを直接変更した。Terraform の state は休止前の値を保持する。最新 main の4つの Terraform ルートが共通の休止設定を読み、対象5スタックの公開停止を維持する。Web 公開スクリプトも配信の有効性を確認できないと中止する。古い checkout、保存済み plan、手動の有効化は使用しない。
- データと認証基盤はそのまま利用する。既存のセッション、レート制限情報、ログは通常の期限が適用される。PITR は移動する復旧期間であり、休止日の永久保存用スナップショットではない。復元演習は未実施。
- ストア掲載の継続、休止案内や規約の別途公開、長期保存用の追加バックアップは運営判断が必要。共有 DNS や会社サイトの配信を停止しない。

## 再開手順

1. 最新 main と保管済みの backend 設定・変数を用意する。AWS STS のアカウント、リージョン、dev、対象の API 名・ID、CloudFront の両別名と S3 オリジンを state と照合する。設定・権限・接続先が不明、または一致しない場合は中断する。
2. 下表の各 state の最新バージョンとロック、DynamoDB の PITR、S3 のバージョン、Cognito のプール、証明書を確認する。Hosted は作業ディレクトリを版ごとに分ける。特に Girls に工房の既定変数を混ぜない。

| Terraform ルート | S3 state のキー |
| --- | --- |
| infra/terraform | tenants/〈照合済み tenant_id〉/terraform.tfstate |
| infra/hosted Girls | minapp/hosted/dev/terraform.tfstate |
| infra/hosted 工房 | minapp/hosted/kobo/dev/terraform.tfstate |
| infra/directory | directory/dev/terraform.tfstate |
| infra/portal | portal/dev/terraform.tfstate |

3. `infra/service-pause.json` の `paused` だけを false にした変更を main に反映する。これだけで AWS の公開設定は切り替わらない。各ルートで照合済みの backend と変数を明示し、新規 plan で実環境との差分を確認する。削除・置換・コード更新・想定外の差分があれば適用せず中断する。
4. テナント、Girls、工房、Directory の順に、対象ごとに次を実行する。PowerShell の `$ApiId` にはその state で確認した ID を設定する。各コマンドが失敗したらそこで中断する。自動デプロイが有効な既定ステージだけが対象。[AWS の手順](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-disable-default-endpoint.html)

   ```powershell
   aws apigatewayv2 update-api --region us-west-2 --api-id $ApiId --no-disable-execute-api-endpoint
   aws apigatewayv2 get-api --region us-west-2 --api-id $ApiId --query DisableExecuteApiEndpoint
   aws apigatewayv2 get-stages --region us-west-2 --api-id $ApiId
   ```

5. false とデプロイ成功を確認し、テナントの GET /tenant-info、両 Hosted の GET /health、Directory の GET /v1/tenants/{登録済みID} が 200 を返すことを確認する。作品とユーザー情報の件数、テスト用アカウントのログイン・作品読み出しを確認する。
6. 最後に CloudFront で portal の出力 cloudfront_distribution_id に一致する配信を選択し、Enable を実行する。Deployed になるまで待ち、両ホストの HTTPS、portal-config.json、girls-config.json、規約、プライバシー、3アプリの接続先と既存作品の表示を確認する。DNS の伝播中は確認完了まで配布を保留する。
7. 5つの新規 plan で公開フラグに差分がないことを確認する。必要な TestFlight のワークフローを Actions で有効化する。障害時は変更した入口のみを逆順に無効化し、paused を true に戻して、休止時の応答と AWS の設定を再確認する。
