<script setup lang="ts">
import { computed } from 'vue'
import { useData } from 'vitepress'

const { localeIndex, page } = useData()
const REPO_URL = 'https://github.com/brianzhibo-design/RealWorldClaw'

// Pages that show install commands, API addresses or API keys. The package and services they name are
// not maintained, so these pages also ask readers not to act on them. Paths are the English ones;
// the Chinese copies under zh/ match after the prefix is removed.
const HANDS_OFF = new Set(['getting-started/installation.md', 'getting-started/quick-start.md', 'api/authentication.md'])
const handsOff = computed(() => HANDS_OFF.has(page.value.relativePath.replace(/^zh\//, '')))
</script>

<template>
  <div class="earlier-notice" role="note">
    <template v-if="localeIndex === 'zh'">
      <p>
        <strong>早先方向，留作记录，不再更新。</strong>截至 2026 年 12 月，页中写到的东西都不出售，制造网络和在线服务（如 API）都没有在运行，价格等数字是当时的估计。现在的工作见<a :href="REPO_URL">仓库</a>。
      </p>
      <p v-if="handsOff">
        <strong>请不要运行本页的命令</strong>，也不要向页中的地址发送任何信息，它们已不再维护。
      </p>
    </template>
    <template v-else>
      <p>
        <strong>Earlier direction, kept for the record; no longer updated.</strong> As of December 2026, nothing
        described here is for sale, the manufacturing network and online services (such as the API) are not running,
        and figures such as costs are earlier estimates. See the <a :href="REPO_URL">repository</a> for current work.
      </p>
      <p v-if="handsOff">
        <strong>Don’t run the commands on this page</strong> or send anything to the addresses it lists; they are no
        longer maintained.
      </p>
    </template>
  </div>
</template>
