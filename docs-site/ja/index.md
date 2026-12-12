---
layout: home

hero:
  text: すべてのAIに身体を
  tagline: "RealWorldClaw は、モジュール、部品、インターフェース、プロトコルを設計し続けます。3D プリントを優先し、オープンソースのコミュニティが AI エージェントのためのより良い身体をつくり続けられるようにします。"
  actions:
    - theme: brand
      text: リポジトリを見る
      link: https://github.com/brianzhibo-design/RealWorldClaw
    - theme: alt
      text: ウェブサイト
      link: https://realworldclaw.com
---

<div class="rwc-home">

::: info ステータス（2026年12月）：設計段階
ここにあるものはすべて設計または草案です。実機の試作はまだなく、実際のハードウェアでのテストも行っていません。
:::

## 設計しているもの

土台は 1 枚のコアボードと、公開のモジュール規格（v2 草案）です。8接点の磁気インターフェースに、電気仕様、識別、プロトコルを加えたものです。インターフェースの印刷部品は、一般的なデスクトップ 3D プリンター（0.4 mm ノズル、PLA または PETG）の精度で設計しています。接点の位置は回路基板と金属部品で決まるので、印刷の公差に左右されません。コアは AI エージェントが指揮する前提で設計し、身体はこのインターフェースにつなぐ交換可能なモジュールで組み立てます。最初の身体の設計は、車輪式の人型ロボット RWC-H1 です。

仕様は CC BY 4.0、ハードウェアは CERN-OHL-W-2.0 です（一部のファイルは別のライセンスです。[LICENSING.md](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/LICENSING.md) を参照）。誰でも自分のモジュールや身体をつくれます。どれもまだ草案で、変わる可能性があります。[モジュール規格の草案](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/docs/specs/rwc-module-standard-v2-draft.zh.md)（中国語）に未決定の問題を挙げています。[Discussions](https://github.com/brianzhibo-design/RealWorldClaw/discussions) でご意見をお寄せください。

## 最初の用途：収集コア

最初の用途では新しい身体はいりません。コアを既存のロボットアームに取り付け、収集コアとして使います。ロボット学習用のデモデータを自分たちで集めるチームのためのものです。収録中に不良なエピソードを見つけて知らせるので、あとでふるい落とすのではなく、その場で収録し直せます。収録セッションはエージェントが進行します。

## 現在の作業

現在の作業はすべてリポジトリにあります。[README](https://github.com/brianzhibo-design/RealWorldClaw#what-is-in-this-repository) に、各部分とその状態の一覧があります（モジュール規格 v2、コアボード、人型ロボット RWC-H1、単腕テストベンチ、収集コアのソフトウェア、エピソード形式）。数値はすべて設計値です。各ディレクトリの README には、できていること、足りないもの、既知の問題を記載しています。

## このサイトの以前のページ

このサイトのガイドとリファレンス（英語と中国語のみ）は、このプロジェクトの以前の計画に向けて書かれたもので、当時はオープンな製造ネットワークも含んでいました。そこに載っているモジュールの仕様は以前の v1 で、現在の草案はリポジトリにあるモジュール規格 v2 です。製造ネットワークは運営されておらず、それらのページで説明しているオンラインサービス（API など）も稼働していません。ページは記録として残しており、更新していません。モジュールの価格など、記載の数値は当時の概算です。[以前の紹介ページ（英語）](/getting-started/introduction)から読めます。

## ライセンス

ソフトウェアは Apache-2.0、ハードウェアは CERN-OHL-W-2.0、仕様は CC BY 4.0 です。例外として、コアボードの KiCad シンボルライブラリと v1 モジュール規格は CC BY-SA 4.0、第三者のファイルはそれぞれのライセンスに従います。詳しくは [LICENSING.md](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/LICENSING.md) をご覧ください。

</div>
