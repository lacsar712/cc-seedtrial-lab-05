export const locksView = `
<section class="view" v-if="tab===6">
  <header class="view-head"><h2>争用锁</h2><p class="muted">发证互斥占位 · 空桩发证互斥</p></header>
  <div class="callout warn">
    正式发证与草案升正须抢「空桩发证互斥」；败方只留「空桩锁争用」审计痕，正式证位禁写。
  </div>
  <div class="toolbar" v-if="canDispatch">
    <input v-model="lockKey" placeholder="锁键 空桩发证互斥 / cert:season:variety" />
    <button class="btn accent" @click="acquireLock">获取</button>
    <button class="btn" @click="releaseLock">释放</button>
    <button class="btn" @click="lockKey='空桩发证互斥'">填互斥键</button>
  </div>
  <table class="data-table">
    <thead><tr><th>键</th><th>持有人</th><th>获取时刻</th><th>TTL</th></tr></thead>
    <tbody>
      <tr v-for="l in locks" :key="l.lock_key">
        <td>
          {{ l.lock_key }}
          <span class="pill warn" v-if="l.lock_key==='空桩发证互斥'">发证互斥</span>
        </td>
        <td>{{ l.holder }}</td><td>{{ l.acquired_at }}</td><td class="num">{{ l.ttl_seconds }}</td>
      </tr>
    </tbody>
  </table>
</section>`;
