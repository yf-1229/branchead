# シリーズの名称

branchead シリーズの表示名と技術識別子の対応表。各サイトの認証方針は [`AUTH.md`](./AUTH.md) を参照。

- **表示名**: UI・カタログ・`<title>`・`og:site_name`・README の見出しに使う名前。
- **技術識別子**: リポジトリ名・ホスト名・Worker 名。表示名ではない。DNS・ブックマーク・OAuth・デプロイに影響するため、原則として表示名に合わせて変更しない（2026-12-03 の Oyster リポジトリ rename は例外で、ホスト名は据え置き）。

## 対応表

| 表示名 | 種別 | リポジトリ名（識別子） | ホスト名（識別子） |
| --- | --- | --- | --- |
| `branchead` | スタジオ / 本サイト | `branchead` | `branchead.com` |
| `Oyster` | プロダクト | `oyster` | `oclabo.branchead.com` |
| `Cycload` | プロダクト | `cycload` | `cycload.branchead.com` |
| `mask` | プロダクト | `mask` | `mask.branchead.com` |
| `jouhou` | プロダクト | `jouhou` | `jouhou.branchead.com` |
| `brancHead` | 旧プロダクト（アーカイブ済み） | `block-thinking` | `block-thinking.branchead.com` |

- 本サイトの Worker 名は `branchead-home`（識別子）。
- `Oyster` の旧表示名は `oclabo`。2026-12-03 にリポジトリ名を `oclabo` から `oyster` へ変更した。ホスト名 `oclabo.branchead.com` は既存リンク・OAuth コールバックの互換性のため据え置き。

## 注意

- `brancHead` / `block-thinking` / `block-thinking.branchead.com` は同じ旧プロダクトを指す。表示名が `brancHead`、リポジトリ名が `block-thinking`、ホスト名が `block-thinking.branchead.com`。現在はアーカイブ済みで、カタログには掲載していない。
- 表示名とホスト名の不一致は意図的。既存リンク・OAuth コールバック・ICS（カレンダー購読）の互換性を保つため、ホスト名は表示名に合わせて変更しない。
- スタジオ名は `branchead`（全小文字）、旧プロダクトの表示名は `brancHead`（H が大文字）。大文字位置だけが違う別名なので取り違えない。
