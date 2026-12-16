<template>
  <div class="housing-page">
    <div class="lab-panel housing-toolbar-panel">
      <div class="housing-toolbar">
        <div class="housing-toolbar-left">
          <el-radio-group v-model="room" size="default">
            <el-radio-button v-for="r in rooms" :key="r" :value="r">{{ r }}</el-radio-button>
          </el-radio-group>
          <el-select v-model="focusStrain" clearable filterable placeholder="按品系聚焦" style="width:142px">
            <el-option v-for="s in roomStrains" :key="s" :value="s" :label="s" />
          </el-select>
          <el-select v-model="kind" clearable placeholder="全部用途" style="width:128px">
            <el-option v-for="k in kinds" :key="k" :value="k" />
          </el-select>
          <el-input v-model="search" clearable placeholder="搜索品系 / 笼号" style="width:190px" />
          <label v-if="!auth.isAdmin && options.my_strains.length" class="focus-mine-toggle" title="开启后优先突出本人负责的笼位，其他笼位淡化显示但仍可点击查看">
            <el-switch v-model="focusMine" size="small" />
            <span>突出我负责的笼位</span>
          </label>
        </div>
        <div class="housing-toolbar-right">
          <el-popover placement="bottom-end" :width="340" trigger="click">
            <template #reference>
              <button type="button" class="palette-trigger-btn">🎨 自定义配色盘</button>
            </template>
            <div class="palette-popover">
              <div class="palette-pop-head">
                <strong>笼位配色自定义</strong>
                <el-button link type="primary" size="small" @click="resetPalette">恢复默认</el-button>
              </div>
              <p class="palette-pop-desc">可分别开关或自定义性别笼、繁育笼、高脂喂养和特殊处理笼的颜色。</p>
              <div v-for="item in paletteItems" :key="item.key" class="palette-row">
                <el-switch v-model="palette[item.key].enabled" size="small" @change="savePalette" />
                <span class="palette-label">{{ item.label }}</span>
                <input
                  type="color"
                  class="palette-color-input"
                  :value="palette[item.key].bg"
                  :disabled="!palette[item.key].enabled"
                  @input="setPaletteColor(item.key, $event.target.value)"
                />
                <div class="palette-swatches">
                  <button
                    v-for="sw in PALETTE_SWATCHES.slice(0, 6)"
                    :key="sw"
                    type="button"
                    class="swatch-dot"
                    :style="{ background: sw }"
                    :disabled="!palette[item.key].enabled"
                    @click="setPaletteColor(item.key, sw)"
                  ></button>
                </div>
              </div>
            </div>
          </el-popover>
          <el-button v-if="auth.canManageLab" type="primary" @click="editCage()">＋ 新增笼位</el-button>
          <el-button @click="showHistory">历史笼位</el-button>
          <el-button v-if="auth.isAdmin" @click="editRack()">新增笼架</el-button>
        </div>
      </div>

      <!-- Color Legend & Quick Filter -->
      <div class="legend-bar">
        <span class="legend-title">笼位筛选（点击高亮）：</span>
        <button
          v-for="item in legendItems"
          :key="item.key"
          type="button"
          class="legend-pill"
          :class="{ active: colorFilter === item.key, disabledColor: !item.enabled }"
          :style="{ '--lbg': item.displayBg, '--lborder': item.displayBorder, '--ltext': item.displayText }"
          @click="colorFilter = colorFilter === item.key ? '' : item.key"
        >
          <span class="legend-swatch" :style="{ background: item.displayBg, borderColor: item.displayBorder }"></span>
          <span>{{ item.label }}</span>
          <small>({{ roomColorCounts[item.key] || 0 }})</small>
        </button>
        <el-button v-if="colorFilter || kind || search || focusStrain" link type="primary" size="small" @click="colorFilter='';kind='';search='';focusStrain=''">清除筛选</el-button>
        <span class="legend-tip">{{ !auth.isAdmin && focusMine ? '淡色为其他品系笼位，仍可直接点击查看与留言' : '点击任意笼位查看详情、改笼号或安排处理' }}</span>
      </div>
    </div>

    <div class="lab-panel pending-panel">
      <LazyDetails ref="pendingPanel" panel-style :initial-open="route.query.pending === '1'">
        <template #summary>待分配位置（{{ unplaced.length }} 个笼位）</template>
        <div class="unplaced-grid">
          <div
            role="button"
            tabindex="0"
            v-for="c in unplaced"
            :key="c.id"
            class="cage-chip"
            :class="[`cage-kind-${inferCageColorKind(c)}`, { 'other-owner': isFadedCage(c) }]"
            :style="cageCardStyle(c)"
            :title="cageTooltip(c)"
            :aria-label="`${c.cage_code}，${cageTypeLabel(c)}，待分配，查看详情`"
            @click="openDetails(c)"
            @keydown.enter.prevent="openDetails(c)"
            @keydown.space.prevent="openDetails(c)"
          >
            <div class="chip-top">
              <span class="chip-code">{{ c.cage_code }}</span>
              <span v-if="c.has_hfd" class="chip-tag-hfd" title="高脂喂养">高脂</span>
              <span v-else-if="c.has_special_treatment" class="chip-tag-special" title="特殊处理">特处</span>
            </div>
            <div class="chip-meta">{{ cageSummaryLine(c) }}</div>
          </div>
        </div>
        <el-empty v-if="!unplaced.length" description="没有待分配笼位" :image-size="40" />
      </LazyDetails>
    </div>

    <div v-if="!roomRacks.length" class="lab-panel"><el-empty description="此房间已预留，尚未配置笼架。" :image-size="65" /></div>

    <section v-for="rack in roomRacks" :key="rack.id" class="lab-panel rack-panel">
      <div class="rack-heading">
        <div class="rack-heading-left">
          <h2 class="lab-title" style="margin:0">{{ rack.room }} · {{ rack.name }}</h2>
          <span class="lab-muted">{{ rackCageCount(rack.id) }} 个在用笼位</span>
        </div>
        <el-button v-if="auth.isAdmin" size="small" @click="editRack(rack)">修改笼架</el-button>
      </div>
      <div v-if="!rack.rows" class="rack-placeholder">排列待配置</div>
      <div v-else class="rack-grid" :style="{gridTemplateColumns:`24px repeat(${rack.columns}, minmax(0,1fr))`}">
        <span aria-hidden="true"></span>
        <span v-for="col in rack.columns" :key="`head-${col}`" class="axis-label">{{ String.fromCharCode(64+col) }}</span>
        <template v-for="row in rack.rows" :key="row">
          <span class="axis-label">{{ rack.rows-row+1 }}</span>
          <div v-for="col in rack.columns" :key="`${row}-${col}`" class="rack-slot" :data-position="(row-1)*rack.columns+col-1" :data-rack="rack.id">
            <div
              role="button"
              tabindex="0"
              v-if="occupant(rack.id,(row-1)*rack.columns+col-1)"
              class="cage-chip positioned"
              :class="[
                `cage-kind-${inferCageColorKind(occupant(rack.id,(row-1)*rack.columns+col-1))}`,
                {
                  dimmed: !matches(occupant(rack.id,(row-1)*rack.columns+col-1)),
                  'other-owner': matches(occupant(rack.id,(row-1)*rack.columns+col-1)) && isFadedCage(occupant(rack.id,(row-1)*rack.columns+col-1)),
                }
              ]"
              :style="cageCardStyle(occupant(rack.id,(row-1)*rack.columns+col-1))"
              :title="cageTooltip(occupant(rack.id,(row-1)*rack.columns+col-1), rack, (row-1)*rack.columns+col-1)"
              :aria-label="`${occupant(rack.id,(row-1)*rack.columns+col-1).cage_code}，${cageTypeLabel(occupant(rack.id,(row-1)*rack.columns+col-1))}，${rack.name} ${positionName(rack,(row-1)*rack.columns+col-1)}，查看详情`"
              @click="openDetails(occupant(rack.id,(row-1)*rack.columns+col-1))"
              @keydown.enter.prevent="openDetails(occupant(rack.id,(row-1)*rack.columns+col-1))"
              @keydown.space.prevent="openDetails(occupant(rack.id,(row-1)*rack.columns+col-1))"
            >
              <div class="chip-top">
                <span class="chip-code">{{ occupant(rack.id,(row-1)*rack.columns+col-1).cage_code }}</span>
                <span v-if="occupant(rack.id,(row-1)*rack.columns+col-1).has_hfd" class="chip-tag-hfd" title="高脂喂养">高脂</span>
                <span v-else-if="occupant(rack.id,(row-1)*rack.columns+col-1).has_special_treatment" class="chip-tag-special" title="特殊处理">特处</span>
              </div>
              <div class="chip-meta">{{ cageSummaryLine(occupant(rack.id,(row-1)*rack.columns+col-1)) }}</div>
            </div>
            <button
              v-else-if="heldSlot(rack.id,(row-1)*rack.columns+col-1)"
              class="empty-slot held-slot"
              type="button"
              :disabled="!heldSlot(rack.id,(row-1)*rack.columns+col-1).can_clear"
              @click="clearSlot(heldSlot(rack.id,(row-1)*rack.columns+col-1),rack)"
            >空笼待撤</button>
            <button v-else class="empty-slot" :aria-label="`${rack.name} ${positionName(rack,(row-1)*rack.columns+col-1)}，未登记本组笼位`" disabled>—</button>
          </div>
        </template>
      </div>
    </section>

    <!-- Tabbed Cage Detail Drawer -->
    <el-drawer v-model="detailOpen" :title="`笼位详情 · ${detail?.cage_code || ''}`" size="min(740px, 96vw)">
      <template v-if="detail">
        <div class="drawer-hero">
          <div class="drawer-hero-tags">
            <span class="cage-type-pill" :style="cageBadgeStyle(detail)">{{ cageTypeLabel(detail) }}</span>
            <el-tag size="small" effect="plain">{{ detail.strain || '未指定品系' }}</el-tag>
            <el-tag size="small" :type="detail.use_state==='in_use'?'success':'info'" effect="plain">
              {{ detail.use_state==='historical'?`历史使用 · ${detail.released_on}`:detail.use_state==='waiting'?(detail.reserved?'待入笼 · 已预留':'待入笼'):'使用中' }}
            </el-tag>
            <span class="lab-muted">{{ historicalDetail?(detail.released_location||detail.room):`${detail.room} · ${detailPosition}` }}</span>
          </div>
          <div v-if="!historicalDetail" class="detail-actions">
            <el-button type="primary" size="small" @click="viewMice(detail)">查看小鼠列表</el-button>
            <el-button v-if="canEdit(detail)" size="small" @click="editCage(detail)">编辑笼位 / 改笼号</el-button>
            <el-button v-if="canEdit(detail)" size="small" @click="litterOpen=true">＋ 登记生鼠</el-button>
            <el-dropdown v-if="canEdit(detail)" trigger="click" @command="planWork">
              <el-button size="small" type="primary" plain>加入待处理 ▾</el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="takeout">安排带出</el-dropdown-item>
                  <el-dropdown-item command="tail">安排剪尾</el-dropdown-item>
                  <el-dropdown-item command="cull">安排淘汰</el-dropdown-item>
                  <el-dropdown-item command="split">安排分笼</el-dropdown-item>
                  <el-dropdown-item command="feedback">反馈数量 / 状况</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button v-if="canEdit(detail)&&detail.use_state==='waiting'&&!detail.reserved" size="small" type="warning" plain @click="cancelActivation(detail)">取消启用</el-button>
          </div>
        </div>

        <!-- Prominent Framed 3-Tab Switcher (Req #1) -->
        <div class="drawer-tab-bar" role="tablist" aria-label="笼位详情栏目切换">
          <button type="button" role="tab" :aria-selected="drawerTab==='overview'" class="drawer-tab-card" :class="{ active: drawerTab==='overview' }" @click="drawerTab='overview'">
            <span class="dt-icon" aria-hidden="true">📋</span>
            <span class="dt-label">概况与小鼠</span>
            <span class="dt-count">{{ detailMice.length }}</span>
          </button>
          <button type="button" role="tab" :aria-selected="drawerTab==='breeding'" class="drawer-tab-card" :class="{ active: drawerTab==='breeding' }" @click="drawerTab='breeding'">
            <span class="dt-icon" aria-hidden="true">🧬</span>
            <span class="dt-label">繁殖周期与窝次</span>
          </button>
          <button type="button" role="tab" :aria-selected="drawerTab==='notes'" class="drawer-tab-card" :class="{ active: drawerTab==='notes' }" @click="drawerTab='notes'">
            <span class="dt-icon" aria-hidden="true">📝</span>
            <span class="dt-label">备注与特殊处理</span>
            <span v-if="detail.has_hfd" class="dt-badge-hfd">高脂</span>
            <span v-else-if="detail.has_special_treatment || detail.treatment" class="dt-badge-special">特处</span>
          </button>
        </div>

        <div v-show="drawerTab==='overview'" class="drawer-tab-pane">
          <el-descriptions :column="2" border size="small" class="mb-3">
            <el-descriptions-item label="笼号">{{ detail.cage_code }}</el-descriptions-item>
            <el-descriptions-item label="笼位用途">{{ detail.kind }}<template v-if="detail.breeding_phase"> · {{ detail.breeding_phase }}</template></el-descriptions-item>
            <el-descriptions-item label="性别组成">{{ genderName(detail.gender) }}</el-descriptions-item>
            <el-descriptions-item label="存活数量">{{ detail.mouse_count }} 只有耳标；{{ detail.untagged }} 只未编号幼鼠<span v-if="detail.unknown_litters">；另有 {{ detail.unknown_litters }} 窝待补</span></el-descriptions-item>
            <el-descriptions-item v-if="detail.mating_date" label="合笼日期" :span="2">{{ detail.mating_date }}</el-descriptions-item>
          </el-descriptions>

          <h3 class="section-sub">笼内存活小鼠</h3>
          <el-table :data="detailMice" v-loading="detailLoading" size="small" border max-height="340" empty-text="当前笼内无有编号存活小鼠">
            <el-table-column prop="mouse_code" label="鼠号" width="110">
              <template #default="{row}">
                <el-button link type="primary" @click="viewMice(detail)">{{ row.mouse_code }}</el-button>
              </template>
            </el-table-column>
            <el-table-column label="性别" width="70"><template #default="{row}">{{ genderName(row.gender) }}</template></el-table-column>
            <el-table-column prop="dob" label="出生日期" width="110" />
            <el-table-column prop="parents" label="父母" min-width="140" show-overflow-tooltip />
            <el-table-column prop="notes" label="备注" min-width="160" show-overflow-tooltip />
          </el-table>

          <template v-if="detail.litters?.length">
            <h3 class="section-sub" style="margin-top:16px">未编号整窝</h3>
            <div v-for="l in detail.litters" :key="l.id" class="litter-record">
              <strong>{{ l.birth_date }} · {{ l.count > 0 ? `${l.count} 只` : '数量待补' }}</strong>
              <p>{{ l.parents }} {{ l.generation }}</p>
              <p v-if="l.notes" class="detail-text">{{ l.notes }}</p>
            </div>
          </template>
        </div>

        <div v-if="visitedTabs.breeding" v-show="drawerTab==='breeding'" class="drawer-tab-pane">
          <BreedingHistory :key="detail.id" :cage-id="detail.id" :strain="detail.strain" :can-edit="canEdit(detail)" @saved="load" />
        </div>

        <!-- Visually Structured Color-Accented Notes & Special Treatment Tab (Req #2) -->
        <div v-if="visitedTabs.notes" v-show="drawerTab==='notes'" class="drawer-tab-pane notes-styled-stack">
          <section class="info-card" :class="detail.has_hfd || detail.has_special_treatment || detail.treatment ? 'info-card-treatment' : 'info-card-muted'">
            <header class="info-card-head">
              <div class="info-card-title">
                <span class="ic-dot ic-dot-amber"></span>
                <span>特殊喂食 / 特殊处理</span>
                <span v-if="detail.has_hfd" class="ic-status-pill hfd">高脂喂养中</span>
                <span v-if="detail.has_special_treatment" class="ic-status-pill special">特殊处理中</span>
              </div>
              <el-button v-if="canEdit(detail) && !historicalDetail" link type="primary" size="small" @click="editCage(detail)">编辑说明</el-button>
            </header>
            <div class="info-card-body">
              <p v-if="detail.treatment" class="detail-text highlight-text">{{ detail.treatment }}</p>
              <p v-else-if="detail.has_hfd" class="detail-text highlight-text">已通过小鼠状态或笼位备注识别为当前高脂喂养笼位。</p>
              <p v-else class="empty-note-text">暂无特殊喂食或处理说明</p>
            </div>
          </section>

          <section class="info-card info-card-origin">
            <header class="info-card-head">
              <div class="info-card-title">
                <span class="ic-dot ic-dot-blue"></span>
                <span>笼位原始备注</span>
              </div>
            </header>
            <div class="info-card-body">
              <p v-if="detail.notes" class="detail-text">{{ detail.notes }}</p>
              <p v-else class="empty-note-text">暂无原始备注</p>
            </div>
          </section>

          <section v-if="detail.observation" class="info-card info-card-obs">
            <header class="info-card-head">
              <div class="info-card-title">
                <span class="ic-dot ic-dot-violet"></span>
                <span>观察记录</span>
              </div>
            </header>
            <div class="info-card-body">
              <p class="detail-text">{{ detail.observation }}</p>
            </div>
          </section>

          <section class="info-card info-card-colony">
            <header class="info-card-head">
              <div class="info-card-title">
                <span class="ic-dot ic-dot-green"></span>
                <span>{{ historicalDetail ? '本轮历史备注' : '实时备注与用鼠留言' }}</span>
              </div>
            </header>
            <div class="info-card-body">
              <ColonyNotes :key="detail.id" :cage-id="detail.id" :read-only="!!historicalDetail" title="" />
            </div>
          </section>
        </div>
      </template>
    </el-drawer>

    <el-dialog v-model="historyOpen" title="历史笼位" width="min(640px, 96vw)">
      <el-table :data="history" v-loading="historyLoading" empty-text="当前房间没有历史笼位" max-height="440">
        <el-table-column prop="cage_code" label="笼号" /><el-table-column prop="strain" label="品系" /><el-table-column prop="released_on" label="清空日期" min-width="110" /><el-table-column label="详情"><template #default="{row}"><el-button link type="primary" @click="openHistory(row)">查看</el-button></template></el-table-column>
      </el-table>
    </el-dialog>

    <el-dialog v-model="cageOpen" :title="cageId ? '编辑笼位信息与位置' : '新增笼位'" width="min(560px, 96vw)">
      <el-form label-position="top" :disabled="busy">
        <el-form-item label="笼号">
          <el-input v-model="cageForm.cage_code" placeholder="品系编号-笼号，如 106-5" maxlength="64" :disabled="!!cageForm.reuse_cage_id" />
          <p v-if="cageId" class="lab-muted" style="margin:4px 0 0">修改笼号后，本笼所有小鼠档案及待处理清单中的笼号将自动同步更新。</p>
        </el-form-item>
        <el-form-item label="房间">
          <el-select v-model="cageForm.room" @change="resetPlacement">
            <el-option v-for="r in rooms" :key="r" :value="r" />
            <el-option v-if="!rooms.includes(cageForm.room)" :value="cageForm.room" :label="`${cageForm.room}（原记录，待确认）`" />
          </el-select>
        </el-form-item>
        <div class="placement-inputs">
          <el-form-item label="实际笼架">
            <el-select v-model="cageForm.rack_id" aria-label="实际笼架" clearable placeholder="待分配" @change="coordinate='' ">
              <el-option v-for="r in editableRacks" :key="r.id" :value="r.id" :label="r.name" />
            </el-select>
          </el-form-item>
          <el-form-item label="笼架坐标">
            <el-input v-model="coordinate" aria-label="笼架坐标" :disabled="!cageForm.rack_id" placeholder="例如 9A 或 A9" maxlength="4" />
          </el-form-item>
        </div>
        <p v-if="chosenRack" class="lab-muted">{{ chosenRack.name }}：行 {{ chosenRack.rows }}→1，列 A→{{ String.fromCharCode(64+chosenRack.columns) }}。保存后自动放入此位置。</p>
        <p v-if="positionProblem" role="alert" class="position-error">{{ positionProblem }}</p>
        <el-form-item label="品系">
          <el-select v-model="cageForm.strain" :disabled="!!cageId && (!auth.isAdmin || currentCage?.use_state === 'in_use' || currentCage?.reserved)" @change="resetReuse">
            <el-option v-for="s in (auth.isAdmin ? options.strains : options.my_strains)" :key="s" :value="s" :label="s" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="!cageId&&reusableCages.length" label="可复用笼号">
          <el-select v-model="cageForm.reuse_cage_id" clearable filterable aria-label="可复用笼号" @change="chooseReuse">
            <el-option v-for="c in reusableCages" :key="c.id" :value="c.id" :label="c.cage_code" />
          </el-select>
        </el-form-item>
        <el-form-item label="笼位用途">
          <el-select v-model="cageForm.kind">
            <el-option v-for="k in kinds" :key="k" :value="k" />
            <el-option v-if="!kinds.includes(cageForm.kind)" :value="cageForm.kind" :label="`${cageForm.kind}（原记录）`" />
          </el-select>
          <p class="lab-muted" style="margin:4px 0 0">繁育笼显示黄色；非繁育雄笼显示蓝色、雌笼显示粉色；混合笼（暂混放雌雄幼鼠）显示白色。</p>
        </el-form-item>
        <el-form-item label="性别组成">
          <el-radio-group v-model="cageForm.gender">
            <el-radio-button value="M">雄（蓝）</el-radio-button>
            <el-radio-button value="F">雌（粉）</el-radio-button>
            <el-radio-button value="M/F">混合（白/繁育黄）</el-radio-button>
            <el-radio-button value="未知">未知</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <p v-if="!['M','F','M/F','未知'].includes(cageForm.gender)" class="lab-muted">性别组成原记录为「{{ cageForm.gender || '空白' }}」，编辑位置时可保留。</p>
        <el-form-item label="特殊喂食 / 特殊处理说明"><el-input type="textarea" :rows="3" v-model="cageForm.treatment" />
          <p class="lab-muted">个体已登记饮食时以最近一次饮食记录为准。停喂请登记「停用高脂」，留言不会改变补料清单。</p>
        </el-form-item>
        <el-alert v-if="cageSaveError" type="error" :title="cageSaveError" :closable="false" show-icon />
      </el-form>
      <template #footer>
        <el-button :disabled="busy" @click="cageOpen=false">取消</el-button>
        <el-button type="primary" :loading="busy" :disabled="!!positionProblem" @click="saveCage">保存笼位及位置</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="rackOpen" title="配置实际笼架排列" width="min(480px, 96vw)">
      <el-form label-position="top">
        <el-form-item label="房间"><el-select v-model="rackForm.room"><el-option v-for="r in rooms" :key="r" :value="r" /></el-select></el-form-item>
        <el-form-item label="实际笼架名称"><el-input v-model="rackForm.name" maxlength="64" /></el-form-item>
        <el-form-item label="行数 × 列数（0表示待配置）"><el-input-number v-model="rackForm.rows" :min="0" :max="20" /> × <el-input-number v-model="rackForm.columns" :min="0" :max="20" /></el-form-item>
        <p class="lab-muted">行从上往下倒序，列从左往右为字母。已有放置记录时，先移回待分配区再更改行列。</p>
      </el-form>
      <template #footer><el-button @click="rackOpen=false">取消</el-button><el-button type="primary" :loading="busy" @click="saveRack">保存排列</el-button></template>
    </el-dialog>
    <LitterBirthDialog v-model="litterOpen" :cages="canEdit(detail)?[detail]:[]" :initial-cage-id="detailId" @saved="load" />
  </div>
</template>

<script setup>
import { ref, reactive, shallowReactive, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { qiwulabApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import BreedingHistory from '@/components/BreedingHistory.vue'
import LazyDetails from '@/components/LazyDetails.vue'
import ColonyNotes from '@/components/ColonyNotes.vue'
import LitterBirthDialog from '@/components/LitterBirthDialog.vue'
import { notifyBreedingUpdated } from '@/utils/breedingReview'
import { useWorkPlanStore } from '@/stores/workPlan'
import {
  HOUSING_COLOR_DEFAULTS, PALETTE_SWATCHES,
  inferCageColorKind, cageTypeLabel, cageStyleFor, cageBadgeStyle,
  deriveColorsFromBg, resolveHousingCardStyle,
} from '@/utils/cageDisplay'

const work = useWorkPlanStore()
function planWork(kind) { const cage_id = detail.value.id; detailOpen.value = false; work.add({ kind, cage_id }) }
const auth = useAuthStore(), router = useRouter(), kinds = ['繁育笼', '同性笼', '混合笼', '特殊喂食', '特殊处理']
const paletteItems = HOUSING_COLOR_DEFAULTS
const paletteStorageKey = `qiwulab-housing-palette-${auth.user?.username || 'user'}`
function defaultPaletteState() {
  return Object.fromEntries(HOUSING_COLOR_DEFAULTS.map(item => [item.key, { ...item, custom: false }]))
}
function loadPaletteState() {
  const base = defaultPaletteState()
  try {
    const saved = JSON.parse(localStorage.getItem(paletteStorageKey))
    if (saved && typeof saved === 'object') {
      for (const item of HOUSING_COLOR_DEFAULTS) {
        if (saved[item.key]) {
          base[item.key] = { ...base[item.key], ...saved[item.key] }
        }
      }
    }
  } catch {}
  return base
}
const palette = reactive(loadPaletteState())
function savePalette() {
  localStorage.setItem(paletteStorageKey, JSON.stringify(palette))
}
function setPaletteColor(key, hex) {
  palette[key].bg = hex
  palette[key].custom = true
  const derived = deriveColorsFromBg(hex)
  palette[key].border = derived.border
  palette[key].text = derived.text
  savePalette()
}
function resetPalette() {
  Object.assign(palette, defaultPaletteState())
  localStorage.removeItem(paletteStorageKey)
  ElMessage.success('已恢复默认笼位配色')
}
const legendItems = computed(() => HOUSING_COLOR_DEFAULTS.map(item => {
  const cfg = palette[item.key]
  const display = cfg.enabled
    ? (cfg.custom ? deriveColorsFromBg(cfg.bg) : { bg: cfg.bg, border: cfg.border, text: cfg.text })
    : { bg: '#F8FAFC', border: '#CBD5E1', text: '#64748B' }
  return { ...item, enabled: cfg.enabled, displayBg: display.bg, displayBorder: display.border, displayText: display.text }
}))
const colorFilter = ref('')
const focusStrain = ref('')
const focusMine = ref(!auth.isAdmin)
const drawerTab = ref('overview')
const visitedTabs = reactive({ breeding: false, notes: false })
watch(drawerTab, tab => { if (tab !== 'overview') visitedTabs[tab] = true }, { flush: 'sync' })
function resetTabs() {
  visitedTabs.breeding = false
  visitedTabs.notes = false
  drawerTab.value = 'overview'
}
const route = useRoute()
const options = reactive({ strains: [], my_strains: [], strain_managers: {} })
function canEdit(c) { return !!c && c.use_state !== 'historical' && auth.canManageLab && (auth.isAdmin || (options.strain_managers[c.strain] || []).includes(auth.user.username)) }
const housing = shallowReactive({ racks: [], cages: [], rooms: ['饲养区', '观察区'], held_slots: [], available_cages: [] })
const rooms = computed(() => housing.rooms), room = ref('饲养区'), kind = ref(''), search = ref(''), busy = ref(false), pendingPanel = ref(null)
watch(room, () => { focusStrain.value = '' })
const roomRacks = computed(() => housing.racks.filter(r => r.room === room.value))

const roomStrains = computed(() => {
  const set = new Set(housing.cages.filter(c => c.room === room.value && c.strain).map(c => c.strain))
  return [...set].sort((a, b) => a.localeCompare(b, 'zh-CN', { numeric: true }))
})

function isMyManagedCage(c) {
  if (!c) return false
  if (auth.isAdmin) return !focusStrain.value || c.strain === focusStrain.value
  return (options.my_strains || []).includes(c.strain)
}

function isFadedCage(c) {
  if (focusStrain.value) return c.strain !== focusStrain.value
  if (!auth.isAdmin && focusMine.value && (options.my_strains || []).length) {
    return !(options.my_strains || []).includes(c.strain)
  }
  return false
}

const roomColorCounts = computed(() => {
  const counts = { male: 0, female: 0, breeding: 0, mixed: 0, hfd: 0, special: 0, unknown: 0 }
  for (const c of housing.cages) {
    if (c.room !== room.value) continue
    const k = inferCageColorKind(c)
    counts[k] = (counts[k] || 0) + 1
    if (c.has_hfd) counts.hfd += 1
    if (c.has_special_treatment) counts.special += 1
  }
  return counts
})

const rackCounts = computed(() => {
  const counts = new Map()
  for (const cage of housing.cages) {
    if (cage.use_state === 'in_use') counts.set(cage.rack_id, (counts.get(cage.rack_id) || 0) + 1)
  }
  return counts
})
function rackCageCount(rackId) { return rackCounts.value.get(rackId) || 0 }

function matchesColorFilter(c) {
  if (!colorFilter.value) return true
  if (colorFilter.value === 'hfd') return !!c.has_hfd
  if (colorFilter.value === 'special') return !!c.has_special_treatment
  return inferCageColorKind(c) === colorFilter.value
}

function matches(c) {
  return (!kind.value || c.kind === kind.value)
    && matchesColorFilter(c)
    && (!search.value || `${c.cage_code} ${c.strain}`.toLowerCase().includes(search.value.toLowerCase()))
}
const cageOrder = new Intl.Collator('zh-CN', { numeric: true })
const unplaced = computed(() => {
  const list = housing.cages.filter(c => c.rack_id === null && matches(c)
    && (c.room === room.value || !rooms.value.includes(c.room)))
  return [...list].sort((a, b) => {
    const aMine = isMyManagedCage(a) ? 0 : 1
    const bMine = isMyManagedCage(b) ? 0 : 1
    if (aMine !== bMine) return aMine - bMine
    return cageOrder.compare(a.cage_code || '', b.cage_code || '')
  })
})
const occupants = computed(() => new Map(housing.cages.filter(c => c.rack_id !== null).map(c => [`${c.rack_id}:${c.position}`, c])))
function occupant(r, p) { return occupants.value.get(`${r}:${p}`) }
const heldSlots = computed(() => new Map(housing.held_slots.map(s => [`${s.rack_id}:${s.position}`, s])))
function heldSlot(r, p) { return heldSlots.value.get(`${r}:${p}`) }
function positionName(r, p) { return `${r.rows - Math.floor(p / r.columns)}${String.fromCharCode(65 + p % r.columns)}` }
function genderName(g) { return { M: '雄', F: '雌', 'M/F': '混合' }[g] || g || '未知' }

function cageCardStyle(c) {
  const s = resolveHousingCardStyle(c, palette)
  return { backgroundColor: s.bg, borderColor: s.border, color: s.text }
}

function cageSummaryLine(c) {
  if (c.use_state === 'waiting') return c.reserved ? '待入笼·预留' : '待入笼'
  const parts = []
  if (c.mouse_count) parts.push(`${c.mouse_count}只`)
  if (c.untagged || c.unknown_litters) parts.push(`+${c.untagged || ''}${c.unknown_litters ? '若干' : ''}幼`)
  if (!parts.length) return cageTypeLabel(c)
  return `${cageStyleFor(c).short} · ${parts.join(' ')}`
}

function cageTooltip(c, rack, pos) {
  const loc = rack ? `${rack.name} ${positionName(rack, pos)}` : `${c.room} 待分配`
  const parts = [`${c.cage_code}（${cageTypeLabel(c)}）`, c.strain || '未指定品系', loc, `有编号 ${c.mouse_count} 只`]
  if (c.untagged) parts.push(`未编号幼鼠 ${c.untagged} 只`)
  if (c.unknown_litters) parts.push(`数量待补 ${c.unknown_litters} 窝`)
  if (c.breeding_phase) parts.push(c.breeding_phase)
  if (c.treatment) parts.push(`处理：${c.treatment}`)
  return parts.join(' | ')
}

function housingError(e, fallback) {
  const detail = e.response?.data?.detail
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail) && detail.length) {
    const fields = { gender: '性别组成', kind: '笼位用途', rack_id: '笼架', position: '笼架坐标', cage_code: '笼号', room: '房间', strain: '品系', treatment: '特殊喂食 / 特殊处理说明' }
    return detail.map(issue => fields[issue.loc?.at(-1)] ? `请核对${fields[issue.loc.at(-1)]}的填写` : `${fallback}，请核对填写内容`).filter((v, i, a) => a.indexOf(v) === i).join('；')
  }
  return fallback
}
function fail(e, fallback) { ElMessage.error(housingError(e, fallback)) }
let housingRequest = 0
async function load() {
  const id = ++housingRequest
  const next = await qiwulabApi.housing()
  if (id === housingRequest) Object.assign(housing, next)
}
function viewMice(c) { router.push({ path: '/mice', query: { cage_id: c.id } }) }
const detailOpen = ref(false), detailId = ref(null), detailMice = ref([]), detailLoading = ref(false)
const historicalDetail = ref(null), historyOpen = ref(false), historyLoading = ref(false), history = ref([])
const detail = computed(() => historicalDetail.value || housing.cages.find(c => c.id === detailId.value))
const detailPosition = computed(() => { const r = housing.racks.find(r => r.id === detail.value?.rack_id); return r ? `${r.name} · ${positionName(r, detail.value.position)}` : '待分配' })
let detailRequest = 0
async function openDetails(c) {
  if (historicalDetail.value || detailId.value !== c.id || !detailOpen.value) resetTabs()
  historicalDetail.value = null; detailId.value = c.id; detailOpen.value = true; detailMice.value = []; detailLoading.value = true
  const request = ++detailRequest
  try {
    const result = await qiwulabApi.mice({ scope: 'all', cage_id: c.id, lifecycle: 'alive', page_size: 500 })
    if (request === detailRequest) detailMice.value = result.items
  } catch (e) { if (request === detailRequest) fail(e, '小鼠信息加载失败') } finally { if (request === detailRequest) detailLoading.value = false }
}
let historyRequest = 0
async function showHistory() {
  const request = ++historyRequest, selectedRoom = room.value
  history.value = []
  historyOpen.value = true
  historyLoading.value = true
  try {
    const rows = await qiwulabApi.cageHistory({ room: selectedRoom })
    if (request === historyRequest && room.value === selectedRoom) history.value = rows
  } catch (e) {
    if (request === historyRequest) fail(e, '历史笼位加载失败')
  } finally { if (request === historyRequest) historyLoading.value = false }
}
async function openHistory(c) {
  const id = ++detailRequest
  try {
    const result = await qiwulabApi.historicalCage(c.id)
    if (id !== detailRequest) return
    historicalDetail.value = result
    detailMice.value = []
    detailLoading.value = false
    resetTabs()
    historyOpen.value = false
    detailOpen.value = true
  } catch (e) { if (id === detailRequest) fail(e, '历史笼位加载失败') }
}
async function clearSlot(slot, rack) {
  try { await ElMessageBox.confirm(`请确认已撤走 ${rack.name} ${positionName(rack, slot.position)} 的空笼。`, '确认撤笼', { confirmButtonText: '已撤走', type: 'warning' }); await qiwulabApi.clearCageSlot(slot.cage_id); await load() }
  catch (e) { if (!['cancel', 'close'].includes(e)) fail(e, '撤笼确认失败') }
}
async function cancelActivation(c) {
  try { await ElMessageBox.confirm(`确认停止启用 ${c.cage_code}，将笼号转为待使用？`, '取消启用', { confirmButtonText: '转为待使用', type: 'warning' }); await qiwulabApi.cancelCageActivation(c.id); detailOpen.value = false; await load() }
  catch (e) { if (!['cancel', 'close'].includes(e)) fail(e, '取消启用失败') }
}
const rackOpen = ref(false), rackId = ref(0), rackForm = reactive({ room: '饲养区', name: '', rows: 0, columns: 0 })
function editRack(r) { rackId.value = r?.id || 0; Object.assign(rackForm, { room: r?.room || room.value, name: r?.name || '', rows: r?.rows || 0, columns: r?.columns || 0 }); rackOpen.value = true }
async function saveRack() { busy.value = true; try { await qiwulabApi.rack(rackId.value, rackForm); rackOpen.value = false; await load(); ElMessage.success('排列已保存') } catch (e) { fail(e, '保存失败') } finally { busy.value = false } }
const cageOpen = ref(false), cageId = ref(0), coordinate = ref(''), cageSaveError = ref(''), cageForm = reactive({ cage_code: '', room: '饲养区', strain: '', gender: '未知', kind: '同性笼', treatment: '', rack_id: null, expected_rack_id: null, expected_position: null, reuse_cage_id: null })
const currentCage = computed(() => housing.cages.find(c => c.id === cageId.value))
const reusableCages = computed(() => housing.available_cages.filter(c => c.room === cageForm.room && c.strain === cageForm.strain))
function chooseReuse(id) { cageForm.reuse_cage_id = id || null; cageForm.cage_code = reusableCages.value.find(c => c.id === id)?.cage_code || '' }
function resetReuse() { if (cageForm.reuse_cage_id) chooseReuse(null) }
const editableRacks = computed(() => housing.racks.filter(r => r.room === cageForm.room && r.rows > 0 && r.columns > 0)), chosenRack = computed(() => editableRacks.value.find(r => r.id === cageForm.rack_id))
const parsedPosition = computed(() => { const r = chosenRack.value; if (!r) return null; const value = coordinate.value.normalize('NFKC').trim().toUpperCase(); const forward = value.match(/^(\d{1,2})\s*([A-T])$/), reverse = value.match(/^([A-T])\s*(\d{1,2})$/); if (!forward && !reverse) return null; const row = Number(forward ? forward[1] : reverse[2]), col = (forward ? forward[2] : reverse[1]).charCodeAt(0) - 65; if (row < 1 || row > r.rows || col >= r.columns) return null; return (r.rows - row) * r.columns + col })
const positionProblem = computed(() => { if (!cageForm.rack_id) return ''; if (parsedPosition.value === null) return '请输入该笼架内的有效坐标，例如 9A。'; if (heldSlot(cageForm.rack_id, parsedPosition.value)) return '该格空笼待撤，请先在笼架图中确认撤笼。'; return '' })
function resetPlacement() { resetReuse(); cageForm.rack_id = null; coordinate.value = '' }
function editCage(c) {
  cageId.value = c?.id || 0; cageSaveError.value = ''
  Object.assign(cageForm, { cage_code: c?.cage_code || '', room: c?.room || room.value, strain: c?.strain || (auth.isAdmin ? '' : options.my_strains[0] || ''), gender: c ? c.gender : '未知', kind: c?.kind ?? '同性笼', treatment: c?.treatment || '', rack_id: c?.rack_id ?? null, expected_rack_id: c?.rack_id ?? null, expected_position: c?.position ?? null, reuse_cage_id: null })
  const r = housing.racks.find(r => r.id === c?.rack_id); coordinate.value = r ? positionName(r, c.position) : ''; cageOpen.value = true
}
async function saveCage() {
  if (positionProblem.value || busy.value) return
  cageSaveError.value = ''
  const occupied = occupant(cageForm.rack_id, parsedPosition.value)
  let replace_cage_id = null
  if (occupied && occupied.id !== cageId.value) {
    try {
      await ElMessageBox.confirm(`此位置已有 ${occupied.cage_code}。确认后将其移至待分配，并把 ${cageForm.cage_code} 放入此位置。小鼠和品系归属保持原样。`, '确认替换位置', { type: 'warning', confirmButtonText: '确认放置' })
      replace_cage_id = occupied.id
    } catch { return }
  }
  busy.value = true
  try {
    await qiwulabApi.cage(cageId.value, { ...cageForm, replace_cage_id, rack_id: cageForm.rack_id || null, position: parsedPosition.value })
    cageOpen.value = false
    notifyBreedingUpdated()
    window.dispatchEvent(new Event('work-plan-updated'))
    ElMessage.success('笼位及位置已保存')
    return
  } catch (e) {
    cageSaveError.value = housingError(e, '笼位保存失败，请重试')
    if (e.response?.status !== 409) return
  } finally { busy.value = false }
  try { await load() } catch (e) { fail(e, '笼位列表刷新失败') }
}
const litterOpen = ref(false)
async function refreshHousing() { try { await load(); if (detailOpen.value && !historicalDetail.value) { if (detail.value) await openDetails(detail.value); else detailOpen.value = false } } catch (e) { fail(e, '笼位列表刷新失败') } }
onMounted(async () => { window.addEventListener('work-plan-updated', refreshHousing); try { const [o] = await Promise.all([qiwulabApi.options(), load()]); Object.assign(options, o) } catch { ElMessage.error('笼位加载失败') } })
onBeforeUnmount(() => window.removeEventListener('work-plan-updated', refreshHousing))
watch([() => route.query.room, () => route.query.pending, () => rooms.value.join('|')], () => {
  if (rooms.value.includes(route.query.room)) room.value = route.query.room
  if (route.query.pending === '1') pendingPanel.value?.expand()
}, { immediate: true })
</script>

<style scoped>
.housing-page { min-width: 0; }
.housing-page * { box-sizing: border-box; }
.housing-toolbar-panel { padding: 14px 16px; }
.housing-toolbar { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.housing-toolbar-left, .housing-toolbar-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.legend-bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 12px; padding-top: 10px; border-top: 1px solid #f1f5f9; font-size: 12px; }
.legend-title { color: #475569; font-weight: 600; }
.legend-pill { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 999px; border: 1.5px solid #e2e8f0; background: #fff; color: #334155; cursor: pointer; font-size: 12px; font-weight: 500; transition: background-color .15s, border-color .15s, color .15s; }
.legend-pill:hover { border-color: var(--lborder); background: var(--lbg); color: var(--ltext); }
.legend-pill.active { border-color: var(--lborder); background: var(--lbg); color: var(--ltext); box-shadow: 0 0 0 2px color-mix(in srgb, var(--lborder) 35%, transparent); font-weight: 700; }
.legend-swatch { width: 12px; height: 12px; border-radius: 3px; border: 1.5px solid; flex-shrink: 0; }
.legend-pill small { color: #64748b; font-weight: 500; }
.legend-tip { color: #94a3b8; margin-left: auto; font-size: 12px; }

.unplaced-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(105px, 1fr)); gap: 8px; }
.cage-chip {
  width: 100%; min-width: 0; border: 1.5px solid #cbd5e1; border-radius: 8px;
  padding: 6px 6px; cursor: pointer; display: flex; flex-direction: column;
  align-items: center; justify-content: center; gap: 2px; line-height: 1.2;
  user-select: none; font-family: inherit; transition: transform .12s, box-shadow .12s, opacity .15s;
}
.cage-chip:hover { transform: translateY(-1px); box-shadow: 0 3px 8px rgba(15, 23, 42, .12); }
.cage-chip:focus-visible, .empty-slot:focus-visible { outline: 2px solid #2563eb; outline-offset: 1px; }
.chip-top { display: flex; align-items: center; justify-content: center; gap: 3px; max-width: 100%; }
.chip-code { font-size: 13px; font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.chip-flag { font-size: 11px; color: #d97706; }
.chip-meta { font-size: 10.5px; opacity: 0.86; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; }

.rack-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.rack-heading-left { display: flex; align-items: baseline; gap: 10px; }
.rack-placeholder { padding: 35px; border: 2px dashed #cbd5e1; text-align: center; color: #64748b; border-radius: 8px; }
.rack-grid { display: grid; gap: 6px; width: 100%; min-width: 0; }
.rack-slot { height: 54px; min-width: 0; padding: 0; }
.axis-label { display: flex; align-items: center; justify-content: center; font-size: 12px; color: #64748b; font-weight: 600; min-height: 22px; }
.empty-slot { border: 1px dashed #d4dde7; width: 100%; height: 100%; background: #f8fafc; border-radius: 8px; color: #b0bdcb; cursor: pointer; font-size: 12px; }
.empty-slot:disabled { cursor: default; }
.empty-slot:enabled:hover { background: #e6f2ff; border-color: #409eff; color: #2563eb; }
.positioned { height: 100%; padding: 4px 5px; }
.dimmed { opacity: .22; }
.held-slot, .held-slot:disabled { color: #855321; background: #fff8e6; border-color: #dcb77e; }


.focus-mine-toggle { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; font-weight: 600; color: #334155; cursor: pointer; padding: 3px 9px; border-radius: 8px; background: #f8fafc; border: 1px solid #e2e8f0; }
.palette-trigger-btn {
  display: inline-flex; align-items: center; gap: 5px; height: 32px; padding: 0 12px;
  border-radius: 8px; border: 1.5px solid #cbd5e1; background: #ffffff; color: #1e293b;
  font: inherit; font-size: 13px; font-weight: 600; cursor: pointer;
  transition: background-color .15s, border-color .15s, color .15s;
}
.palette-trigger-btn:hover { background: #eff6ff; border-color: #2563eb; color: #1d4ed8; }
.palette-popover { display: flex; flex-direction: column; gap: 8px; }
.palette-pop-head { display: flex; justify-content: space-between; align-items: center; }
.palette-pop-desc { margin: 0; font-size: 12px; color: #64748b; line-height: 1.45; }
.palette-row { display: flex; align-items: center; gap: 8px; padding: 5px 0; border-top: 1px solid #f1f5f9; }
.palette-label { width: 62px; font-size: 12.5px; font-weight: 600; color: #334155; }
.palette-color-input { width: 28px; height: 24px; padding: 0; border: 1px solid #cbd5e1; border-radius: 5px; cursor: pointer; background: none; }
.palette-color-input:disabled { opacity: 0.35; cursor: not-allowed; }
.palette-swatches { display: flex; align-items: center; gap: 4px; margin-left: auto; }
.swatch-dot { width: 17px; height: 17px; border-radius: 4px; border: 1px solid #94a3b8; cursor: pointer; padding: 0; }
.swatch-dot:disabled { opacity: 0.35; cursor: not-allowed; }
.legend-pill.disabledColor { opacity: 0.65; }
.chip-tag-hfd, .chip-tag-special {
  font-size: 9.5px; font-weight: 700; line-height: 1; padding: 2px 4px; border-radius: 4px; flex-shrink: 0;
}
.chip-tag-hfd { background: #ea580c; color: #ffffff; }
.chip-tag-special { background: #7c3aed; color: #ffffff; }
.cage-chip.other-owner { opacity: 0.36; filter: saturate(0.45); }
.cage-chip.other-owner:hover { opacity: 0.92; filter: saturate(0.95); }

/* Prominent Framed Drawer Tab Bar (Req #1) */
.drawer-tab-bar {
  display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px;
  margin-bottom: 16px;
}
.drawer-tab-card {
  display: flex; align-items: center; justify-content: center; gap: 6px;
  padding: 10px 10px; border-radius: 10px; border: 1.5px solid #cbd5e1;
  background: #f8fafc; color: #475569; font: inherit; font-size: 13px; font-weight: 600;
  cursor: pointer; white-space: nowrap;
  transition: background-color .16s cubic-bezier(0.22, 1, 0.36, 1), border-color .16s cubic-bezier(0.22, 1, 0.36, 1), color .16s cubic-bezier(0.22, 1, 0.36, 1), box-shadow .16s cubic-bezier(0.22, 1, 0.36, 1);
}
.drawer-tab-card:hover { background: #eff6ff; border-color: #93c5fd; color: #1d4ed8; }
.drawer-tab-card.active {
  background: #ffffff; border-color: #2563eb; color: #1d4ed8; font-weight: 700;
  box-shadow: 0 3px 10px rgba(37, 99, 235, 0.14);
}
.dt-icon { font-size: 14px; line-height: 1; }
.dt-count {
  padding: 1px 7px; border-radius: 999px; font-size: 11.5px; font-weight: 700;
  background: #e2e8f0; color: #334155; font-variant-numeric: tabular-nums;
}
.drawer-tab-card.active .dt-count { background: #dbeafe; color: #1d4ed8; }
.dt-badge-hfd { padding: 1px 6px; border-radius: 999px; font-size: 10.5px; font-weight: 700; background: #ffedd5; color: #c2410c; border: 1px solid #fb923c; }
.dt-badge-special { padding: 1px 6px; border-radius: 999px; font-size: 10.5px; font-weight: 700; background: #ede9fe; color: #6d28d9; border: 1px solid #a78bfa; }
.drawer-tab-pane { min-width: 0; }

/* Color-Accented Structured Notes & Treatment Cards (Req #2) */
.notes-styled-stack { display: flex; flex-direction: column; gap: 14px; }
.info-card {
  border-radius: 10px; border: 1px solid #e2e8f0; border-left-width: 4px;
  background: #ffffff; overflow: hidden; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
}
.info-card-head {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 9px 14px; border-bottom: 1px solid #f1f5f9; background: #f8fafc;
}
.info-card-title { display: flex; align-items: center; gap: 8px; font-size: 13.5px; font-weight: 700; color: #0f172a; }
.info-card-body { padding: 12px 14px; }
.ic-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
.ic-dot-amber { background: #f59e0b; }
.ic-dot-blue { background: #3b82f6; }
.ic-dot-violet { background: #8b5cf6; }
.ic-dot-green { background: #10b981; }
.info-card-treatment { border-color: #fde68a; border-left-color: #f59e0b; background: #fffdf5; }
.info-card-treatment .info-card-head { background: #fef3c7; border-bottom-color: #fde68a; }
.info-card-muted { border-left-color: #94a3b8; }
.info-card-origin { border-left-color: #3b82f6; }
.info-card-origin .info-card-head { background: #eff6ff; border-bottom-color: #dbeafe; }
.info-card-obs { border-left-color: #8b5cf6; }
.info-card-obs .info-card-head { background: #f5f3ff; border-bottom-color: #ede9fe; }
.info-card-colony { border-left-color: #10b981; }
.info-card-colony .info-card-head { background: #ecfdf5; border-bottom-color: #d1fae5; }
.ic-status-pill { padding: 1px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }
.ic-status-pill.hfd { background: #ea580c; color: #ffffff; }
.ic-status-pill.special { background: #7c3aed; color: #ffffff; }
.highlight-text { color: #7c2d12; font-weight: 600; margin: 0; }
.empty-note-text { margin: 0; font-size: 13px; color: #94a3b8; font-style: italic; }

.drawer-hero { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px 14px; margin-bottom: 14px; display: flex; flex-direction: column; gap: 10px; }
.drawer-hero-tags { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.cage-type-pill { display: inline-flex; align-items: center; padding: 2px 9px; border-radius: 999px; border: 1.5px solid; font-size: 12px; font-weight: 700; }
.detail-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.detail-actions .el-button + .el-button { margin-left: 0; }
.section-sub { font-size: 14px; font-weight: 650; color: #0f172a; margin: 10px 0 8px; }
.detail-text { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 13px; line-height: 1.7; color: #334155; }
.litter-record { padding: 10px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; margin-bottom: 8px; }
.placement-inputs { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.position-error { color: #b42318; font-size: 13px; }
.el-dialog .el-select { width: 100%; }

@media (max-width: 600px) {
  .rack-grid { gap: 3px; }
  .rack-slot { height: 46px; }
  .chip-code { font-size: 10.5px; }
  .chip-meta { font-size: 9px; }
  .housing-page .lab-panel { padding: 10px; }
  .placement-inputs { gap: 8px; }
  .axis-label { font-size: 11px; }
  .legend-tip { margin-left: 0; }
}
</style>
