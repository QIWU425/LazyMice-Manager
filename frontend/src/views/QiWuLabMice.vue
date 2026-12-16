<template>
  <div class="lab-mice-page" :class="{'expanded-list':expanded}">
    <!-- Admin Strain-First Directory Stage (Instant open, avoids loading all strains at once) -->
    <section v-if="showStrainGate" class="strain-directory">
      <header class="sd-header">
        <div class="sd-title-block">
          <h1>选择品系进入小鼠列表</h1>
          <p class="sd-subtitle">
            共 <strong>{{ strainCards.length }}</strong> 个品系 · <strong>{{ totalLiveAllStrains }}</strong> 只在笼小鼠 · <strong>{{ totalActiveCages }}</strong> 个在用笼位，先选品系可秒开列表
          </p>
        </div>
        <div class="sd-controls">
          <el-input v-model="strainGateSearch" placeholder="按品系名或负责人筛选" clearable style="width:220px" />
          <button type="button" class="sd-all-btn" @click="enterStrain('')">查看全部品系</button>
        </div>
      </header>

      <div v-if="filteredStrainCards.length" class="sd-grid">
        <button
          v-for="card in filteredStrainCards"
          :key="card.strain"
          type="button"
          class="sd-card"
          @click="enterStrain(card.strain)"
        >
          <div class="sd-card-top">
            <span class="sd-strain-name">{{ card.strain }}</span>
            <span class="sd-mouse-num">{{ card.mouseCount }}<small> 只</small></span>
          </div>
          <div class="sd-card-meta">
            <span>{{ card.cageCount }} 笼在用</span>
            <span v-if="card.breedingCount">· {{ card.breedingCount }} 繁育笼</span>
          </div>
          <div class="sd-card-managers">
            负责人：{{ card.managersLabel }}
          </div>
        </button>
      </div>
      <el-empty v-else description="没有匹配的品系" :image-size="64" />
    </section>

    <template v-else>
    <!-- Zone 1: Dedicated Horizontal Strain Switcher Ribbon (Clearly separated above filters) -->
    <div class="lab-panel strain-ribbon">
      <div class="strain-ribbon-left">
        <el-radio-group v-if="auth.user?.role==='researcher'" v-model="filters.scope" size="small" @change="scopeChanged">
          <el-radio-button value="mine">我的品系</el-radio-button>
          <el-radio-button value="all">全部查询</el-radio-button>
        </el-radio-group>
        <button v-else-if="auth.isAdmin" type="button" class="strain-home-btn" @click="showStrainGate=true">
          ← 品系总览
        </button>
      </div>
      <div class="strain-strip" role="tablist" aria-label="按品系切换小鼠列表">
        <button
          type="button"
          role="tab"
          :aria-selected="!filters.strain"
          class="strain-seg"
          :class="{ active: !filters.strain }"
          @click="pickStrain('')"
        >
          <span>{{ filters.scope==='mine' && !auth.isAdmin ? '我的全部品系' : '全部品系' }}</span>
          <span class="strain-seg-count">{{ scopeLiveTotal }}</span>
        </button>
        <button
          v-for="s in strainChoices"
          :key="s"
          type="button"
          role="tab"
          :aria-selected="filters.strain===s"
          class="strain-seg"
          :class="{ active: filters.strain===s }"
          @click="pickStrain(s)"
        >
          <span>{{ s }}</span>
          <span class="strain-seg-count">{{ strainStatsMap.get(s)?.mouseCount ?? 0 }}</span>
        </button>
      </div>
    </div>

    <!-- Zone 2: Clean Query & Lifecycle Filter Strip -->
    <div class="lab-panel filter-panel">
      <div class="query-strip">
        <el-radio-group v-model="filters.lifecycle" size="small" class="lifecycle-seg" @change="lifecycleChanged">
          <el-radio-button value="alive">在笼小鼠</el-radio-button>
          <el-radio-button value="departed">带出与死亡</el-radio-button>
          <el-radio-button value="missing">下落不明</el-radio-button>
          <el-radio-button value="all">全部</el-radio-button>
        </el-radio-group>

        <div class="query-inputs">
          <el-select-v2 v-model="filters.cage_id" :options="cageOptions" placeholder="筛选笼位（含类型）" filterable clearable class="cage-filter-select" @change="search" aria-label="笼位筛选">
            <template #default="{ item }">
              <div class="cage-opt-row">
                <span class="cage-opt-code">{{ item.cage.cage_code }}</span>
                <span class="cage-mini-tag" :style="cageBadgeStyle(item.cage)">{{ cageTypeLabel(item.cage) }}</span>
                <span class="cage-opt-sub">{{ item.cage.room }} · {{ item.cage.mouse_count }}只</span>
              </div>
            </template>
          </el-select-v2>
          <el-input v-model="filters.keyword" placeholder="鼠号 / 曾用名 / 亲本 / 备注" clearable class="keyword-search-input" @clear="search" @keyup.enter="search" />
        </div>

        <div class="query-right">
          <el-button size="small" :type="advancedOpen || advancedCount ? 'primary' : ''" :plain="!advancedOpen" :aria-expanded="advancedOpen" aria-controls="advanced-filters" @click="advancedOpen=!advancedOpen">
            高级筛选{{ advancedCount ? ` (${advancedCount})` : '' }} {{ advancedOpen ? '▴' : '▾' }}
          </el-button>
          <el-button v-if="hasActiveFilters" link type="primary" size="small" @click="reset">重置筛选</el-button>
        </div>
      </div>

      <!-- Collapsible Advanced Filters -->
      <div v-if="advancedMounted" v-show="advancedOpen" class="advanced-panel" id="advanced-filters">
        <div class="advanced-row">
          <el-select v-model="filters.responsible" placeholder="全部负责人" clearable style="width:140px" @change="search" aria-label="负责人筛选">
            <el-option v-for="p in options.people" :key="p.username" :label="p.name" :value="p.username" />
          </el-select>
          <el-select v-model="filters.gender" placeholder="全部性别" clearable style="width:110px" @change="search">
            <el-option label="雄鼠" value="M" /><el-option label="雌鼠" value="F" /><el-option label="未知" value="未知" />
          </el-select>
          <el-select v-model="agePreset" placeholder="日龄阶段" style="width:165px" @change="setAge" aria-label="日龄阶段">
            <el-option label="全部日龄" value="all" />
            <el-option label="新生 / 未断奶（<21天）" value="newborn" />
            <el-option label="21～55天" value="young" />
            <el-option label="成年（≥56天）" value="adult" />
            <el-option label="自定义日龄" value="custom" disabled />
          </el-select>
          <div class="age-range">
            <span class="lab-muted">日龄</span>
            <el-input-number v-model="filters.min_days" :min="0" :controls="false" placeholder="最小" style="width:72px" @change="search" />
            <span>—</span>
            <el-input-number v-model="filters.max_days" :min="0" :controls="false" placeholder="最大" style="width:72px" @change="search" />
          </div>
          <el-checkbox v-model="filters.pending" @change="search">待剪尾</el-checkbox>
          <el-select v-model="filters.mark" placeholder="标记筛选" clearable style="width:130px" aria-label="标记筛选" @change="search">
            <el-option label="任意标记" value="__any__" />
            <el-option v-for="l in markLabels" :key="l" :label="l" :value="l" />
          </el-select>
        </div>
        <div class="advanced-row">
          <el-select v-model="sortMode" style="width:190px" aria-label="排序方式" @change="saveSort">
            <el-option v-for="o in sortOptions" :key="o.value" :label="'排序：'+o.label" :value="o.value" />
          </el-select>
          <el-checkbox v-model="filters.has_litters" @change="search">有 Litter 记录</el-checkbox>
          <el-input v-model="filters.litter_keyword" placeholder="Litter 窝次 / 日期" clearable style="width:160px" @clear="search" @keyup.enter="search" />
          <el-date-picker v-model="filters.mating_from" type="date" value-format="YYYY-MM-DD" placeholder="交配日期起" style="width:140px" @change="search" />
          <el-date-picker v-model="filters.mating_to" type="date" value-format="YYYY-MM-DD" placeholder="交配日期止" style="width:140px" @change="search" />
          <el-switch v-model="geneColors" active-text="基因型色块" @change="saveGeneColors" />
          <el-button size="small" @click="reset">重置全部</el-button>
          <el-button v-if="auth.isAdmin" size="small" @click="router.push('/mice-archive')">旧版批量编辑</el-button>
          <SourceRecords :strains="filters.scope==='mine' ? options.my_strains : options.strains" />
        </div>
      </div>

      <!-- Compact Active Filter Summary -->
      <div class="filter-meta-row">
        <span class="total-badge">共 <b>{{ total }}</b> 只匹配档案</span>
        <span class="filter-summary-text">{{ filterSummary }}</span>
        <span v-if="geneColors" class="gene-legend">
          <span v-for="t in GENOTYPE_TYPES" :key="t.key" class="gene-chip" :style="{background:t.bg,color:t.color}">{{ t.label }}</span>
        </span>
      </div>
    </div>

    <LitterBirthDialog v-model="birthOpen" :cages="birthCages" :initial-cage-id="birthCages.some(c=>c.id===filters.cage_id)?filters.cage_id:null" @saved="onBirthSaved" />
    <MouseIntakeDialog v-model="intakeOpen" :litter="intakeLitter" :cages="intakeCages" :strains="intakeStrains" :current-cage="filters.cage_id" @saved="refreshAfterIntake" />

    <!-- Prominent Horizontal 2-Sheet Bar + Table-Adjacent Prominent Tools -->
    <div class="sheet-bar-shell">
      <div class="sheet-tabs" role="tablist" aria-label="小鼠档案与窝次视图切换">
        <button type="button" role="tab" :aria-selected="activeSheet==='mice'" class="sheet-tab" :class="{active: activeSheet==='mice'}" @click="switchSheet('mice')">
          <span class="sheet-tab-icon" aria-hidden="true">📋</span>
          <span class="sheet-tab-title">编号小鼠档案</span>
          <span class="sheet-pill">{{ total }}</span>
        </button>
        <button type="button" role="tab" :aria-selected="activeSheet==='litters'" class="sheet-tab sheet-tab-litter" :class="{active: activeSheet==='litters'}" @click="switchSheet('litters')">
          <span class="sheet-tab-icon" aria-hidden="true">🍼</span>
          <span class="sheet-tab-title">Litter 窝次</span>
          <span class="sheet-pill">{{ shownLitters.length }} 窝</span>
          <span v-if="dueLitterCount" class="sheet-pill-warn">{{ dueLitterCount }} 待剪尾</span>
        </button>
      </div>
      <div class="sheet-bar-actions">
        <button v-if="activeSheet==='mice'" type="button" class="tool-btn-prominent" :class="{ active: actionsPinned }" :aria-expanded="actionsPinned" @click="toggleActionsPinned" :title="actionsPinned ? '收起右侧常驻操作栏' : '展开并长期显示右侧操作栏'">
          <span>{{ actionsPinned ? '◨ 收起操作栏' : '◧ 展开操作栏' }}</span>
        </button>
        <el-popover v-if="activeSheet==='mice'" placement="bottom-end" :width="240" trigger="click">
          <template #reference>
            <button type="button" class="tool-btn-prominent">
              <span>⊞ 显示列（{{ visibleColumns.length }}/{{ columns.length }}）</span>
            </button>
          </template>
          <el-checkbox-group v-model="visibleColumns" class="column-choices">
            <el-checkbox v-for="c in columns" :key="c.key" :value="c.key">{{ c.label }}</el-checkbox>
          </el-checkbox-group>
          <div style="margin-top:8px;padding-top:8px;border-top:1px solid #f1f5f9;display:flex;justify-content:space-between">
            <el-button link size="small" @click="resetColumnWidths">重置列宽</el-button>
            <el-button link size="small" @click="visibleColumns=[...initialColumns]">默认列</el-button>
          </div>
        </el-popover>
        <button type="button" class="tool-btn-prominent" :class="{ active: expanded }" @click="expanded=!expanded">
          <span>{{ expanded ? '✕ 退出全屏' : '⛶ 全屏视图' }}</span>
        </button>
        <el-button v-if="auth.canManageLab" type="primary" plain size="small" class="register-birth-button" @click="birthOpen=true">＋ 登记新生整窝</el-button>
        <el-button v-if="auth.canManageLab" type="primary" size="small" @click="openIntake()">＋ 录入小鼠</el-button>
      </div>
    </div>

    <!-- Sheet 1: Full-Flow Excel-Resizable Mouse Table (Lightweight DOM — 1 shared menu for all rows) -->
    <div v-show="activeSheet==='mice'" class="lab-panel table-panel sheet-body-panel" :class="{ 'actions-pinned': actionsPinned }">
      <MouseGrid :rows="rows" :columns="gridColumns" :loading="loading" :selectable="auth.canManageLab"
        v-model:selection="picked" :can-batch="canBatch" :cell-style="markCellStyle"
        :filters="columnFilters" :load-options="loadColumnOptions" :sort-dir="mouseCodeSortDir"
        @filter="applyValueFilter" @sort="applyMouseCodeSort" @resize="onColResize">
        <template #cell="{row,col}">
            <div v-if="col.key === 'mouse_code'" class="mouse-code-cell" :title="row.marks?.length ? `${row.mouse_code} · 标记：${row.marks.map(m=>m.label).join('、')}` : row.mouse_code">
              <button type="button" class="cell-link mouse-code-btn" :title="archiveName(row)" @click="openDetail(row)">{{ row.mouse_code }}</button>
              <span v-if="row.identity_pending" class="pending-ear">身份待确认</span>
              <span v-if="row.former_codes?.length" class="former-ear" :title="archiveName(row)">（曾用名：{{ row.former_codes.join('、') }}）</span>
              <span v-for="m in row.marks" :key="m.id" class="mark-chip" :style="{'--c':noteColor(m.color)}" :title="`${m.label} · ${personName(m.author)} · ${(m.created_at||'').replace('T',' ')}${m.note?'\n'+m.note:''}`">{{ m.label }}</span>
            </div>
            <div v-else-if="col.key === 'current_status'"  class="status-cell">
              <button v-if="canSetStatus(row)" type="button" class="status-tag clickable" :style="row.current_status?statusTagStyle(row.current_status.kind):{}" :title="statusTitle(row)" @click.stop="openRowMenu('status', row, $event)">{{ row.current_status?.kind || '设置状态' }} ▾</button>
              <span v-else-if="row.current_status" class="status-tag" :style="statusTagStyle(row.current_status.kind)" :title="statusTitle(row)">{{ row.current_status.kind }}</span>
              <span v-else class="lab-muted">—</span>
              <span v-if="row.tail_pending" class="tail-badge">待剪尾</span>
            </div>
            <span v-else-if="col.gene" class="gene-result" :class="{'gene-block':geneColors&&genotypeStyle(geneValue(row,col.gene))}" :style="geneColors?genotypeStyle(geneValue(row,col.gene)):null" :title="geneValue(row, col.gene)">{{ geneValue(row, col.gene) }}</span>
            <div v-else-if="col.key === 'cage_code'" class="cage-cell">
              <template v-if="row.cage_id">
                <button type="button" class="cell-link" @click="filters.cage_id = row.cage_id; search()">{{ row.cage_code }}</button>
                <span v-if="rowCageTypeLabel(row)" class="cage-mini-tag" :style="rowCageBadgeStyle(row)">{{ rowCageTypeLabel(row) }}</span>
              </template>
              <span v-else>—</span>
              <small v-if="primaryRetirement(row)" class="parent-event" :title="row.parent_retirements.map(e=>e.text).join('\n')">{{ primaryRetirement(row).label }} {{ primaryRetirement(row).date }}</small>
            </div>
            <div v-else-if="col.key === 'notes'">
              <span v-if="row.latest_note" class="latest-note" :style="{'--c':noteColor(row.latest_note.color)}" :title="`${row.latest_note.source}${row.latest_note.date?' · '+row.latest_note.date:''}\n${row.latest_note.text}`"><i class="note-dot"></i><small v-if="row.latest_note.date">{{ row.latest_note.date.slice(2).replaceAll('-','.') }}</small>{{ row.latest_note.text }}</span>
              <small v-if="row.cage_id&&primaryRetirement(row)" class="parent-event" :title="row.parent_retirements.map(e=>e.text).join('\n')">{{ primaryRetirement(row).summary }}</small>
              <span v-else-if="!row.latest_note">—</span>
            </div>
            <span v-else class="cell-ellipsis" :class="{'litter-summary':col.key==='breeding_litters'}" :title="String(display(row,col.key))">{{ display(row,col.key) }}</span>
        </template>
        <template #controls>
          <button type="button" class="action-pin-btn" aria-expanded="false" @click.stop="toggleActionsPinned" title="点击展开并长期显示操作栏">展开操作 ◧</button>
          <div class="action-col-header">
            <span>操作</span>
            <button type="button" class="action-collapse-btn" aria-expanded="true" @click.stop="toggleActionsPinned" title="收起操作栏">收起 ◨</button>
          </div>
        </template>
        <template #actions="{row}">
            <div class="row-actions">
              <button type="button" class="row-act-btn" @click="openDetail(row)">档案</button>
              <button v-if="canEdit(row)&&!['死亡','下落不明','出笼'].includes(row.status)" type="button" class="row-act-btn primary" @click="openMoveDialog([row])">换笼</button>
              <button v-if="canEdit(row)" type="button" class="row-act-btn" @click="openProcedure(row)">用途</button>
              <button v-if="auth.canManageLab" type="button" class="row-act-btn" @click.stop="openRowMenu('mark', row, $event)">标记 ▾</button>
              <button v-if="canEdit(row)&&row.cage_id&&row.status!=='死亡'&&row.status!=='下落不明'" type="button" class="row-act-btn primary" @click.stop="openRowMenu('work', row, $event)">待处理 ▾</button>
            </div>
            <div class="row-actions-compact">
              <button type="button" class="compact-act-trigger" @click.stop="openRowMenu('all', row, $event)">操作 ▾</button>
            </div>
        </template>
      </MouseGrid>
      <el-pagination class="pagination" v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[50,100,200,500]" :total="total" layout="total, sizes, prev, pager, next" @size-change="search" @current-change="load" />
    </div>

    <!-- Single Shared Lightweight Floating Row Menu (replaces 600 per-row Element dropdown instances) -->
    <Teleport to="body">
      <div v-if="rowMenu.open" class="shared-row-menu" :style="{ left: rowMenu.left + 'px', top: rowMenu.top + 'px' }" @click.stop>
        <template v-if="rowMenu.type==='all' && rowMenu.row">
          <button type="button" class="srm-item" @click="pickDirectAction('detail')">查看 / 编辑档案</button>
          <button v-if="canEdit(rowMenu.row)&&!['死亡','下落不明','出笼'].includes(rowMenu.row.status)" type="button" class="srm-item primary" @click="pickDirectAction('move')">更换笼位（写备注）</button>
          <button v-if="canEdit(rowMenu.row)" type="button" class="srm-item" @click="pickDirectAction('procedure')">用途与处理</button>
          <button v-if="auth.canManageLab" type="button" class="srm-item" @click="pickMarkMenu({custom:true})">添加 / 修改标记</button>
          <template v-if="auth.canManageLab && rowMenu.row.marks?.length">
            <button v-for="m in rowMenu.row.marks" :key="'all-rm'+m.id" type="button" class="srm-item danger" @click="pickMarkMenu({remove:m})">取消「{{ m.label }}」</button>
          </template>
          <template v-if="canEdit(rowMenu.row)&&rowMenu.row.cage_id&&rowMenu.row.status!=='死亡'&&rowMenu.row.status!=='下落不明'">
            <div class="srm-divider"></div>
            <div class="srm-section-label">加入待处理清单</div>
            <button type="button" class="srm-item" @click="pickWorkMenu('takeout')">加入带出</button>
            <button v-if="rowMenu.row.tail_can_plan" type="button" class="srm-item" @click="pickWorkMenu('tail')">加入剪尾</button>
            <button type="button" class="srm-item danger" @click="pickWorkMenu('cull')">加入淘汰</button>
            <button type="button" class="srm-item primary" @click="pickWorkMenu('split')">加入分笼</button>
            <button type="button" class="srm-item" @click="pickWorkMenu('feedback')">加入反馈</button>
          </template>
        </template>
        <template v-else-if="rowMenu.type==='status' && rowMenu.row">
          <button type="button" class="srm-item primary" @click="pickStatusMenu('')">＋ 自定义状态</button>
          <div class="srm-divider"></div>
          <button v-for="k in statusKinds" :key="k" type="button" class="srm-item" @click="pickStatusMenu(k)">
            <span class="status-dot" :style="{background:statusColor(k)}"></span>{{ k }}
          </button>
        </template>
        <template v-else-if="rowMenu.type==='mark' && rowMenu.row">
          <button v-for="p in markPresets" :key="p.label" type="button" class="srm-item" @click="pickMarkMenu({add:p})">
            <span class="status-dot" :style="{background:noteColor(p.color)}"></span>{{ p.label }}
          </button>
          <button type="button" class="srm-item" @click="pickMarkMenu({custom:true})">自定义标记…</button>
          <template v-if="rowMenu.row.marks?.length">
            <div class="srm-divider"></div>
            <button v-for="m in rowMenu.row.marks" :key="'rm'+m.id" type="button" class="srm-item danger" @click="pickMarkMenu({remove:m})">取消「{{ m.label }}」</button>
          </template>
        </template>
        <template v-else-if="rowMenu.type==='work' && rowMenu.row">
          <button type="button" class="srm-item" @click="pickWorkMenu('takeout')">加入带出</button>
          <button v-if="rowMenu.row.tail_can_plan" type="button" class="srm-item" @click="pickWorkMenu('tail')">加入剪尾</button>
          <button type="button" class="srm-item danger" @click="pickWorkMenu('cull')">加入淘汰</button>
          <button type="button" class="srm-item primary" @click="pickWorkMenu('split')">加入分笼</button>
          <button type="button" class="srm-item" @click="pickWorkMenu('feedback')">加入反馈</button>
        </template>
      </div>
    </Teleport>

    <!-- Sheet 2: Litter & Unnumbered Newborn Pups Workspace -->
    <div v-if="activeSheet==='litters'" class="lab-panel sheet-body-panel litter-sheet-panel">
      <section class="litter-sheet-section">
        <div class="litter-sheet-head">
          <div>
            <h3>当前未编号整窝幼鼠（{{ shownLitters.length }} 窝）</h3>
            <p class="lab-muted" style="margin:2px 0 0">登记新生后自动同步繁殖笼备注与对应亲本 Litter 窝次；满 {{ litterCandidates.tail_age_days }} 天自动提醒剪尾。</p>
          </div>
          <el-button v-if="auth.canManageLab" type="primary" plain size="small" @click="birthOpen=true">＋ 登记新生整窝</el-button>
        </div>
        <el-table :data="shownLitters" border stripe size="small" class="excel-flow-table" :default-sort="litterSort" @sort-change="saveLitterSort" empty-text="当前筛选条件下暂无未编号整窝幼鼠">
          <el-table-column prop="cage_code" label="笼号" width="110" resizable sortable :sort-method="(a,b)=>naturalCompare(a.cage_code,b.cage_code)"><template #default="{row}"><b>{{ row.cage_code || '未入笼' }}</b></template></el-table-column>
          <el-table-column prop="location" label="实际位置" min-width="190" resizable sortable show-overflow-tooltip />
          <el-table-column prop="strain" label="品系" width="105" resizable sortable />
          <el-table-column prop="dob" label="出生日期" width="110" resizable sortable />
          <el-table-column prop="age_days" label="日龄" width="76" resizable sortable><template #default="{row}">{{ row.age_days }} 天</template></el-table-column>
          <el-table-column prop="count" label="未编号数量" width="105" resizable sortable :sort-method="(a,b)=>(a.count??-1)-(b.count??-1)"><template #default="{row}">{{ row.count??'若干' }} 只</template></el-table-column>
          <el-table-column prop="parents" label="亲本" min-width="150" resizable show-overflow-tooltip />
          <el-table-column prop="due_date" label="剪尾适龄日期" width="115" resizable sortable />
          <el-table-column label="剪尾提醒" width="105" resizable><template #default="{row}"><el-tag size="small" :type="row.tail_excluded?'info':row.due_today?'warning':''" effect="plain">{{ row.tail_excluded?'已暂停提醒':row.due_today?'待剪尾':'未到期' }}</el-tag></template></el-table-column>
          <el-table-column label="操作" fixed="right" width="338" :resizable="false"><template #default="{row}"><div v-if="canEdit(row)" class="row-actions">
            <el-button link type="primary" size="small" @click="openIntake(row)">登记已剪尾</el-button>
            <el-dropdown trigger="click" @command="kind=>work.add({kind,cage_id:row.cage_id,litter_id:row.id})"><el-button link type="primary" size="small">待处理 ▾</el-button><template #dropdown><el-dropdown-menu><el-dropdown-item command="takeout">加入带出</el-dropdown-item><el-dropdown-item v-if="!row.tail_excluded" command="tail">加入剪尾</el-dropdown-item><el-dropdown-item command="cull">整窝淘汰</el-dropdown-item><el-dropdown-item command="split">整窝分笼</el-dropdown-item><el-dropdown-item command="feedback">加入反馈</el-dropdown-item></el-dropdown-menu></template></el-dropdown>
            <el-button link size="small" :loading="togglingTail===row.id" :disabled="togglingTail!==null" @click="toggleLitterTail(row)">{{ row.tail_excluded?'恢复提醒':'暂停提醒' }}</el-button>
            <el-button v-if="row.count==null" link size="small" @click="editQuantity(row)">补数量</el-button>
            <el-button link type="danger" size="small" @click="deleteLitter(row)">删除</el-button>
          </div></template></el-table-column>
        </el-table>
      </section>

      <section class="litter-sheet-section" style="margin-top:18px" v-loading="litterParentsLoading">
        <div class="litter-sheet-head">
          <div>
            <h3>繁殖亲本 Litter 窝次总表（{{ litterParentTotal }} 只亲本）</h3>
            <p class="lab-muted" style="margin:2px 0 0">按当前筛选条件汇总所有带有窝次记录（L1 / L2 / …）的繁殖亲本，点击亲本或「管理窝次」可直接查看或增补窝次。</p>
          </div>
          <el-button size="small" @click="loadLitterParents">刷新窝次总表</el-button>
        </div>
        <el-table :data="litterParentRows" border stripe size="small" class="excel-flow-table" empty-text="当前筛选条件下暂无已关联 Litter 窝次的亲本记录">
          <el-table-column prop="mouse_code" label="亲本鼠号" width="115" resizable fixed>
            <template #default="{row}"><el-button link type="primary" class="mouse-code-btn" @click="openDetail(row, 'breeding')">{{ row.mouse_code }}</el-button></template>
          </el-table-column>
          <el-table-column prop="gender" label="性别" width="74" resizable><template #default="{row}">{{ display(row, 'gender') }}</template></el-table-column>
          <el-table-column prop="strain" label="品系" width="105" resizable />
          <el-table-column label="当前笼位" width="160" resizable>
            <template #default="{row}">
              <div class="cage-cell">
                <template v-if="row.cage_id">
                  <b>{{ row.cage_code }}</b>
                  <span v-if="rowCageTypeLabel(row)" class="cage-mini-tag" :style="rowCageBadgeStyle(row)">{{ rowCageTypeLabel(row) }}</span>
                </template>
                <span v-else class="lab-muted">{{ row.status }}</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="mating_date" label="最近交配日" width="110" resizable />
          <el-table-column label="窝次数" width="76" align="center" resizable><template #default="{row}"><b>{{ row.breeding_litters?.length || 0 }}</b></template></el-table-column>
          <el-table-column label="Litter 窝次明细（L1 / L2 / …）" min-width="320" resizable>
            <template #default="{row}">
              <div class="litter-chips-wrap">
                <span v-for="l in row.breeding_litters" :key="l.id" class="litter-badge-chip" :class="l.state">
                  <b>{{ l.label }}</b>
                  <span>{{ l.birth_date || '日期未填' }}</span>
                  <small>{{ l.male_count != null && l.female_count != null ? `${l.male_count}♂${l.female_count}♀` : `${l.total_count ?? '若干'}只` }}</small>
                </span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="操作" fixed="right" width="110" :resizable="false">
            <template #default="{row}">
              <el-button link type="primary" size="small" @click="openDetail(row, 'breeding')">管理窝次</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-pagination v-if="litterParentTotal > 50" class="pagination" v-model:current-page="litterParentPage"
          :page-size="50" :total="litterParentTotal" layout="total, prev, pager, next" @current-change="loadLitterParents" />
      </section>
    </div>

    <!-- Floating Bottom Batch Action Bar -->
    <transition name="batch-slide">
      <div v-if="picked.length" class="floating-batch-bar">
        <div class="batch-count">
          <span>已选 <b>{{ picked.length }}</b> 只</span>
          <small>{{ pickedSummary }}</small>
        </div>
        <el-button size="small" type="success" :loading="openingGel" @click="startGel" title="直接打开画板，不加入待处理清单">鼠尾鉴定</el-button>
        <button class="gel-pin" type="button" :aria-pressed="collectGel" @click="collectGel = !collectGel"
          title="开启后切换品系或筛选条件也保留勾选，仅用于鉴定">{{ collectGel ? '✓ 已保留跨品系勾选' : '跨品系选鼠' }}</button>
        <template v-if="!collectGel">
        <div class="batch-divider"></div>
        <div class="batch-group">
          <span class="batch-group-label">直接修改</span>
          <el-button size="small" type="primary" plain @click="openBatchStatus">批量设置状态</el-button>
          <el-button size="small" type="primary" @click="openMoveDialog(picked)">更换笼位（写备注）</el-button>
          <el-button size="small" @click="openMark(picked)">标记</el-button>
          <el-dropdown v-if="pickedMarkOptions.length" trigger="click" @command="label=>batchCancelMarks(label)">
            <el-button size="small" type="danger" plain>取消标记 ▾</el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item v-for="opt in pickedMarkOptions" :key="opt.label" :command="opt.label">
                  <span class="status-dot" :style="{background:noteColor(opt.color)}"></span>取消「{{ opt.label }}」（{{ opt.count }}只）
                </el-dropdown-item>
                <el-dropdown-item divided command="">取消所选全部标记</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <el-dropdown trigger="click" @command="excluded=>batchToggleTailExclusion(excluded)">
            <el-button size="small">剪尾提醒 ▾</el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item :command="true">批量排除待剪尾提醒</el-dropdown-item>
                <el-dropdown-item :command="false">批量恢复待剪尾提醒</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
        <div class="batch-divider"></div>
        <div class="batch-group">
          <span class="batch-group-label">加入待处理清单</span>
          <el-button size="small" @click="batchAdd('cull','带出')">带出</el-button>
          <el-button size="small" :disabled="!picked.every(m=>m.tail_can_plan)" :title="picked.every(m=>m.tail_can_plan)?'可手动安排提前剪尾':'所选小鼠中有已处理或已排除剪尾的记录'" @click="batchAdd('tail')">剪尾</el-button>
          <el-button size="small" type="danger" plain @click="batchAdd('cull','淘汰')">淘汰</el-button>
          <el-button size="small" type="primary" plain @click="batchAdd('split')">安排分笼</el-button>
          <el-button size="small" @click="batchAdd('feedback')">反馈</el-button>
        </div>
        </template>
        <el-button size="small" text class="batch-clear-btn" @click="clearPicked">清除</el-button>
      </div>
    </transition>

    <!-- Directly Editable Tabbed Mouse Detail Drawer (No nested modal for editing!) -->
    <el-drawer v-model="detailOpen" destroy-on-close :title="`小鼠档案 · ${archiveName(active)}`" size="min(760px, 95vw)">
      <template v-if="active">
        <div class="drawer-top-summary">
          <div class="drawer-badges">
            <el-tag size="small">{{ active.strain }}</el-tag>
            <el-tag v-if="active.identity_pending" size="small" type="warning">身份待确认</el-tag>
            <el-tag size="small" type="info" effect="plain">{{ display(active, 'gender') }}</el-tag>
            <span v-if="active.current_status" class="status-tag" :style="statusTagStyle(active.current_status.kind)">{{ active.current_status.kind }}</span>
            <el-tag size="small" :type="active.status==='死亡'?'danger':active.status==='出笼'?'warning':'success'" effect="plain">{{ active.status }}</el-tag>
            <template v-if="active.cage_id">
              <span class="cage-mini-tag" :style="rowCageBadgeStyle(active)">{{ active.cage_code }} · {{ rowCageTypeLabel(active) }}</span>
            </template>
          </div>
          <div v-if="canEdit(active) && !active.identity_pending && active.status!=='死亡'" class="drawer-quick-ops">
            <el-button size="small" type="warning" plain @click="recordFate('出笼')" :disabled="active.status==='出笼'">登记带出</el-button>
            <el-button size="small" type="danger" plain @click="recordFate('死亡')">确认死亡</el-button>
          </div>
        </div>

        <el-tabs v-model="detailTab" class="detail-tabs">
          <!-- Tab 1: Direct Editable Profile & Cage -->
          <el-tab-pane label="基本信息与笼位" name="info">
            <el-form label-position="top" :disabled="!canEdit(active)" class="inline-edit-form">
              <div class="edit-grid-2">
                <el-form-item label="耳标（区分大小写）">
                  <div class="ear-control">
                    <el-input :model-value="active.mouse_code" readonly aria-label="当前耳标" />
                    <el-button v-if="canEdit(active)" type="primary" plain :disabled="saving" @click="earOpen=true">
                      {{ active.identity_pending ? '核实身份' : '更换耳标' }}
                    </el-button>
                  </div>
                </el-form-item>
                <el-form-item label="性别">
                  <el-radio-group v-model="recordForm.gender">
                    <el-radio-button value="M">雄 M</el-radio-button>
                    <el-radio-button value="F">雌 F</el-radio-button>
                    <el-radio-button value="未知">未知</el-radio-button>
                  </el-radio-group>
                </el-form-item>
                <el-form-item label="出生日期">
                  <el-date-picker v-model="recordForm.dob" type="date" value-format="YYYY-MM-DD" clearable style="width:100%" />
                </el-form-item>
                <el-form-item label="代数">
                  <el-input v-model="recordForm.generation" maxlength="64" />
                </el-form-item>
              </div>

              <el-form-item label="亲本">
                <el-input v-model="recordForm.parents" placeholder="父本: D100; 母本: D101" maxlength="256" />
                <small v-if="active.parents_display && active.parents_display !== recordForm.parents && recordForm.parents === active.parents"
                  class="lab-muted">{{ active.parents_display }}</small>
              </el-form-item>

              <el-form-item label="所属笼位（自行换笼可直接选择并填写原因）">
                <el-select-v2 v-model="recordForm.cage_id" :options="recordCageOptions" filterable style="width:100%" :disabled="['死亡','出笼','下落不明'].includes(active?.status)">
                  <template #default="{ item }">
                    <div class="cage-opt-row">
                      <span class="cage-opt-code">{{ item.cage.cage_code }}</span>
                      <span class="cage-mini-tag" :style="cageBadgeStyle(item.cage)">{{ cageTypeLabel(item.cage) }}</span>
                      <span class="cage-opt-sub">{{ cageLocationShort(item.cage) }} · {{ item.cage.mouse_count }}只</span>
                    </div>
                  </template>
                </el-select-v2>
                </el-form-item>

              <div v-if="cageChangedInDrawer" class="cage-reason-box">
                <el-form-item label="更换笼位原因（必填，将自动写入备注）" required style="margin-bottom:6px">
                  <el-input v-model="recordForm.cage_change_reason" type="textarea" :rows="2" maxlength="2000" placeholder="例如：自行调整笼位、合笼配对、笼内密度过高分笼…" />
                </el-form-item>
                <div class="reason-presets">
                  <button v-for="r in moveReasonPresets" :key="r" type="button" class="preset-chip" @click="recordForm.cage_change_reason=r">{{ r }}</button>
                </div>
              </div>

              <div class="edit-grid-2">
                <el-form-item label="负责人">
                  <el-select v-model="profileForm.responsible" clearable :disabled="!auth.isAdmin" style="width:100%">
                    <el-option v-for="p in options.people" :key="p.username" :value="p.username" :label="p.name" />
                  </el-select>
                </el-form-item>
                <el-form-item label="已剪尾日期">
                  <el-date-picker v-model="profileForm.tail_sampled_at" type="date" value-format="YYYY-MM-DD" clearable style="width:100%" />
                </el-form-item>
              </div>
              <el-checkbox v-model="profileForm.tail_excluded" style="margin-bottom:12px">手动排除待剪尾提醒</el-checkbox>

              <el-form-item label="档案备注">
                <el-input v-model="recordForm.notes" type="textarea" :rows="4" maxlength="50000" />
              </el-form-item>

              <div v-if="canEdit(active)" class="drawer-save-bar">
                <el-button type="primary" :loading="saving" :disabled="active.identity_pending" @click="saveAllDetail">保存档案与笼位修改</el-button>
                <el-button @click="syncDetailForms(active)">还原修改</el-button>
              </div>
            </el-form>
          </el-tab-pane>

          <!-- Tab 2: Genotypes & Breeding -->
          <el-tab-pane label="基因型与繁殖" name="breeding" lazy>
            <section v-if="active.parent_retirements?.length" class="detail-card">
              <h3>笼位去雄与亲本去留</h3>
              <p v-for="event in active.parent_retirements" :key="event.id" class="parent-event">{{ event.text }}</p>
            </section>
            <section class="detail-card genes-card">
              <h3>多基因结果</h3>
              <div class="gene-table-scroll">
                <table class="gene-summary">
                  <thead><tr><th v-for="gene in detailGenes" :key="gene">{{ gene }}</th></tr></thead>
                  <tbody><tr><td v-for="gene in detailGenes" :key="gene">{{ geneValue(active,gene) }}</td></tr></tbody>
                </table>
              </div>
            </section>
            <BreedingHistory :key="'breeding-'+active.id+'-'+active.mouse_code" :mouse-id="active.id" :mouse-code="active.mouse_code" :gender="active.gender" :strain="active.strain" :can-edit="canEdit(active)" @saved="load" />
          </el-tab-pane>

          <!-- Tab 3: Procedures & Notes -->
          <el-tab-pane label="用途与备注" name="notes" lazy>
            <section class="detail-card notes-card">
              <ColonyNotes :key="active.id" :mouse-id="active.id" title="实时备注与换笼记录" hint="新备注和换笼原因会自动显示为列表中的「最新备注」。" placeholder="填写备注，例如体重、实验安排、繁殖情况…" @saved="load" />
            </section>
            <section class="detail-card treatment-card">
              <div class="card-head-row">
                <h3 style="margin:0">用途与处理历史</h3>
                <el-button v-if="canEdit(active)" size="small" type="primary" plain @click="openProcedure(active)">＋ 新增用途 / 处理</el-button>
              </div>
              <el-empty v-if="!history.length" description="尚无处理记录" :image-size="45" />
              <div v-for="h in history" :key="h.id" class="history-entry">
                <strong>{{ h.purpose }}</strong>
                <div>处理：{{ h.treatment_at || '未填写' }} · 带出：{{ h.removed_at || '未带出' }}</div>
                <div v-if="h.notes">{{ h.notes }}</div>
                <small>{{ personName(h.operator) }}</small>
              </div>
            </section>
          </el-tab-pane>

          <!-- Tab 4: History & Danger Zone -->
          <el-tab-pane label="历史与高级" name="archive">
            <MouseArchiveRecords v-if="detailTab==='archive'" :mouse-id="active.id" :raw-notes="active.notes || ''" :refresh-key="archiveVersion" />
            <div style="margin-top:14px"><SourceRecords :key="'source-'+active.id" :mouse-id="active.id" /></div>
            <div v-if="canEdit(active)" class="danger-zone">
              <div>
                <strong>误录作废并释放耳标</strong>
                <p class="lab-muted" style="margin:2px 0 0">仅用于核对确认后的错误录入档案，作废后旧档案和原因仍留档。</p>
              </div>
              <el-button type="danger" plain size="small" @click="openVoidEntry(active)">误录作废…</el-button>
            </div>
          </el-tab-pane>
        </el-tabs>
      </template>
    </el-drawer>

    <!-- Direct Single / Batch Cage Move Dialog (Requirement #1) -->
    <el-dialog v-model="moveForm.open" :title="`更换笼位 · ${moveForm.targets.length} 只小鼠`" width="min(560px, 96vw)" :close-on-click-modal="!saving">
      <div class="move-summary-box">
        <div v-for="m in moveForm.targets" :key="m.id" class="move-mouse-chip">
          <b>{{ m.mouse_code }}</b>
          <span>{{ m.gender==='M'?'♂':m.gender==='F'?'♀':'?' }}</span>
          <small>原：{{ m.cage_code || '未入笼' }}</small>
        </div>
      </div>
      <el-form label-position="top" :disabled="saving">
        <el-form-item label="目标笼位（同品系）" required>
          <el-select-v2 v-model="moveForm.target_cage_id" :options="moveCageOptions" filterable style="width:100%" placeholder="选择目标笼位">
            <template #default="{ item }">
              <div class="cage-opt-row">
                <span class="cage-opt-code">{{ item.cage.cage_code }}</span>
                <span class="cage-mini-tag" :style="cageBadgeStyle(item.cage)">{{ cageTypeLabel(item.cage) }}</span>
                <span class="cage-opt-sub">{{ cageLocationShort(item.cage) }} · {{ item.cage.mouse_count }}只</span>
              </div>
            </template>
          </el-select-v2>
          </el-form-item>
        <el-form-item label="换笼日期">
          <el-date-picker v-model="moveForm.on_date" type="date" value-format="YYYY-MM-DD" :clearable="false" :disabled-date="afterLabToday" />
        </el-form-item>
        <el-form-item label="换笼原因（必填，自动写入小鼠备注）" required>
          <el-input v-model="moveForm.reason" type="textarea" :rows="3" maxlength="2000" placeholder="请说明更换笼位的原因，例如合笼配对、分笼扩繁、同性合笼等" />
          <div class="reason-presets" style="margin-top:6px">
            <button v-for="r in moveReasonPresets" :key="r" type="button" class="preset-chip" @click="moveForm.reason=r">{{ r }}</button>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="moveForm.open=false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="confirmMove">确认更换笼位</el-button>
      </template>
    </el-dialog>

    <!-- Void Entry Dialog -->
    <el-dialog v-model="voidForm.open" title="误录作废并释放耳标" width="min(620px,95vw)" append-to-body
      :show-close="!voidForm.saving" :close-on-click-modal="!voidForm.saving" :close-on-press-escape="!voidForm.saving">
      <div v-loading="voidForm.loading">
        <el-alert v-if="voidForm.error" :title="voidForm.error" type="error" show-icon :closable="false" />
        <template v-if="voidForm.preview">
          <p><strong>{{ voidForm.preview.mouse_code }}</strong> · {{ voidForm.preview.strain }}</p>
          <p class="lab-muted">作废后档案从小鼠列表移出，旧记录和更正原因留档。请根据核对结果决定是否释放耳标。</p>
          <div v-if="voidForm.preview.evidence.length" class="void-checks">
            <strong>请核对以下关联</strong>
            <ul><li v-for="evidence in voidForm.preview.evidence" :key="evidence">{{ evidence }}</li></ul>
          </div>
          <p v-else class="lab-muted">未发现关联的鉴定、繁育或处理记录。</p>
          <div v-if="voidForm.preview.release_conflicts.length" class="void-checks">
            <strong>其他记录仍引用此耳标</strong>
            <ul><li v-for="conflict in voidForm.preview.release_conflicts" :key="conflict">{{ conflict }}</li></ul>
          </div>
          <el-form label-position="top" :disabled="voidForm.saving">
            <el-form-item label="耳标处理">
              <el-radio-group v-model="voidForm.release" aria-label="耳标处理">
                <el-radio :value="true" :disabled="voidForm.preview.release_conflicts.length>0">作废并释放耳标</el-radio>
                <el-radio :value="false">作废但保留耳标</el-radio>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="作废原因"><el-input v-model="voidForm.reason" aria-label="作废原因" maxlength="2000" type="textarea" :rows="2" /></el-form-item>
            <el-form-item label="输入原耳标确认"><el-input v-model="voidForm.code" aria-label="输入原耳标确认" maxlength="64" /></el-form-item>
          </el-form>
        </template>
      </div>
      <template #footer>
        <el-button :disabled="voidForm.saving" @click="voidForm.open=false">取消</el-button>
        <el-button type="danger" :loading="voidForm.saving" :disabled="!canSubmitVoid" @click="saveVoidEntry">确认作废</el-button>
      </template>
    </el-dialog>

    <!-- Status Dialog -->
    <el-dialog v-model="statusOpen" :title="isBatchStatus ? '批量设置状态 · ' + statusTargets.length + ' 只' : '更新状态 · ' + (statusTarget?.mouse_code || '')"
               width="min(490px, 96vw)" :top="isBatchStatus ? '7vh' : '15vh'" @opened="focusStatusInput" :show-close="!saving" :close-on-click-modal="false" :close-on-press-escape="!saving">
      <template v-if="isBatchStatus">
        <div class="status-recipients" aria-label="本次设置状态的鼠号">
          <span v-for="m in statusTargets" :key="m.id" :title="[m.strain, m.current_status?.kind || m.status].join(' · ')">{{ m.mouse_code }}</span>
        </div>
      </template>
      <div class="status-shortcuts" aria-label="常用状态">
        <button v-for="kind in ['剪尾', '分笼', '离乳', '待用']" :key="kind" type="button" :disabled="saving"
                :aria-label="(isBatchStatus ? '批量选择' : '选择') + kind" :aria-pressed="selectedKind === kind"
                :style="{ '--kind-color': statusColor(kind) }" @click="chooseStatus(kind)">{{ kind }}</button>
        <button type="button" :disabled="saving" :aria-pressed="!statusKinds.includes(selectedKind)"
                style="--kind-color:#475569" @click="chooseStatus('')">自定义</button>
      </div>
      <el-form label-position="top" :disabled="saving" @submit.prevent>
        <el-form-item label="状态" :error="statusTooLong ? '状态最多 32 个字，请缩短后再保存' : ''">
          <div class="status-entry">
            <el-input ref="statusInput" v-model="statusForm.kind" aria-label="状态" clearable
                      placeholder="直接输入自定义状态" autocomplete="off" @focus="selectPresetText">
              <template #suffix><span v-if="statusForm.kind" class="status-length">{{ statusLength }}/32</span></template>
            </el-input>
            <el-dropdown trigger="click" :disabled="saving" :max-height="268" @command="chooseStatus">
              <el-button :disabled="saving" aria-label="选择已有状态">已有状态 ▾</el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item v-for="kind in recentStatuses" :key="kind" :command="kind">
                    <span class="status-dot" :style="{ background: statusColor(kind) }"></span><span class="recent-status-name">{{ kind }}</span>
                  </el-dropdown-item>
                  <el-dropdown-item v-for="(kind,i) in statusKinds" :key="kind" :command="kind" :divided="i === 0 && !!recentStatuses.length">
                    <span class="status-dot" :style="{ background: statusColor(kind) }"></span>{{ kind }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
        </el-form-item>
        <el-form-item label="日期"><el-date-picker v-model="statusForm.on_date" type="date" value-format="YYYY-MM-DD" :clearable="false" :disabled-date="afterLabToday" /></el-form-item>
        <el-form-item :label="isFate ? '原因（必填）' : '说明（可选）'"><el-input v-model="statusForm.note" type="textarea" aria-label="状态说明" :rows="3" maxlength="2000" /></el-form-item>
        <el-alert v-if="isFate" type="warning" :closable="false" show-icon :title="'登记' + selectedKind + '会把所选小鼠标记为' + (selectedKind === '带出' ? '出笼' : '死亡') + '并解除笼位关联。'" />
        <p v-else-if="selectedKind === '剪尾'" class="lab-muted">同时记为已剪尾，不再出现在待剪尾提醒中。</p>
        <p v-else-if="selectedKind === '分笼'" class="lab-muted">仅登记分笼状态，保留当前笼位。如需移动小鼠，请使用“更换笼位”。</p>
        <p v-else-if="isBatchStatus" class="lab-muted">按所选日期写入每只小鼠的状态记录，不加入待处理清单。</p>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="statusOpen = false">取消</el-button>
        <el-button :type="isFate ? 'danger' : 'primary'" :disabled="!selectedKind || statusTooLong" :loading="saving" @click="saveStatus">{{ isBatchStatus ? '确认设置 ' + statusTargets.length + ' 只' : '保存状态' }}</el-button>
      </template>
    </el-dialog>

    <!-- Mark Dialog -->
    <el-dialog v-model="markOpen" :title="`添加标记 · ${markTargets.length} 只`" width="min(480px, 96vw)">
      <p class="lab-muted">{{ markTargets.map(m=>m.mouse_code).join('、') }}</p>
      <el-form label-position="top">
        <el-form-item label="标记名称"><el-select v-model="markForm.label" filterable allow-create default-first-option placeholder="选择或输入，如 备选繁殖" @change="pickPreset"><el-option v-for="p in markPresets" :key="p.label" :value="p.label" /><el-option v-for="l in markLabels.filter(l=>!markPresets.some(p=>p.label===l))" :key="l" :value="l" /></el-select></el-form-item>
        <el-form-item label="标记颜色与色号"><el-color-picker v-model="markForm.color" :predefine="palette" /><el-input v-model="markForm.color" placeholder="#2563EB" maxlength="7" style="width:130px;margin-left:12px" /><div class="shared-palette"><button v-for="color in palette" :key="color" type="button" :style="{background:color}" :title="color" @click="markForm.color=color"></button></div></el-form-item>
        <el-form-item label="说明（写入备注，可选）"><el-input v-model="markForm.note" type="textarea" :rows="2" maxlength="1000" placeholder="例如：基因型合适，适龄后用于新建繁殖笼" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="markOpen=false">取消</el-button><el-button type="primary" :loading="saving" @click="saveMark">保存标记</el-button></template>
    </el-dialog>

    <!-- Batch Add to Work Plan Dialog -->
    <el-dialog v-model="batchOpen" :title="`批量加入${batchReview.label} · ${batchReview.targets.length} 只`" width="min(560px, 96vw)" :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
      <p class="lab-muted">处理日期 {{ batchReview.plan?.scheduled_on }}</p>
      <div class="batch-review-targets" aria-label="待确认小鼠">
        <div v-for="group in batchGroups" :key="group.id">
          <strong>{{ group.label }}</strong>
          <p v-for="[cage, codes] in group.cages" :key="cage">{{ cage }}：{{ codes.join('、') }}</p>
        </div>
      </div>
      <el-form label-position="top" :disabled="saving">
        <template v-if="batchReview.kind==='split'">
        <el-form-item label="目标笼位">
          <el-radio-group v-model="splitForm.mode" class="mb8"><el-radio-button value="existing">已有笼位</el-radio-button><el-radio-button value="new">新增笼位</el-radio-button></el-radio-group>
          <el-select-v2 v-if="splitForm.mode==='existing'" v-model="splitForm.target_cage_id" :options="splitCageOptions" filterable style="width:100%" placeholder="选择同品系笼位">
            <template #default="{ item }">
              <div class="cage-opt-row">
                <span class="cage-opt-code">{{ item.cage.cage_code }}</span>
                <span class="cage-mini-tag" :style="cageBadgeStyle(item.cage)">{{ cageTypeLabel(item.cage) }}</span>
                <span class="cage-opt-sub">{{ cageLocationShort(item.cage) }} · {{ item.cage.mouse_count }}只</span>
              </div>
            </template>
          </el-select-v2>
          <div v-else class="new-cage">
            <el-input v-model="splitForm.cage_code" placeholder="新笼号" style="width:140px" />
            <el-select v-model="splitForm.room" style="width:120px" @change="splitForm.rack_id=null"><el-option v-for="r in rooms" :key="r" :value="r" /></el-select>
            <el-select v-model="splitForm.rack_id" clearable placeholder="笼架（可空）" style="width:130px"><el-option v-for="r in racks.filter(r=>r.room===splitForm.room&&r.rows)" :key="r.id" :value="r.id" :label="r.name" /></el-select>
            <el-input v-model="splitForm.coordinate" :disabled="!splitForm.rack_id" placeholder="坐标如 9A（可空）" style="width:140px" />
          </div>
        </el-form-item>
        <el-form-item label="性别确认"><el-radio-group v-model="splitForm.gender"><el-radio-button value="未知">按小鼠记录 / 现场确认</el-radio-button><el-radio-button value="M">雄</el-radio-button><el-radio-button value="F">雌</el-radio-button></el-radio-group></el-form-item>
        </template>
        <el-form-item :label="batchReview.kind==='feedback'?'反馈说明':'补充备注（可选）'">
          <el-input v-model="batchReview.text" type="textarea" :rows="3" maxlength="2000" show-word-limit aria-label="批量处理备注" />
        </el-form-item>
      </el-form>
      <template #footer><el-button :disabled="saving" @click="batchOpen=false">取消</el-button><el-button type="primary" :loading="saving" @click="confirmBatch">确认加入清单</el-button></template>
    </el-dialog>

    <!-- Procedure Dialog -->
    <EarChangeDialog v-model="earOpen" :mouse="active" @saved="earSaved" />
    <el-dialog v-model="procedureOpen" :title="`用途与处理 · ${active?.mouse_code || ''}`" width="560px">
      <el-form label-position="top"><el-form-item label="用途 / 实验名称"><el-input v-model="procedureForm.purpose" maxlength="256" /></el-form-item>
        <el-form-item label="处理时间"><el-date-picker v-model="procedureForm.treatment_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" /></el-form-item>
        <el-form-item label="实际带出时间（填写后会解除当前笼位关联）"><el-date-picker v-model="procedureForm.removed_at" :disabled="['死亡','出笼','下落不明'].includes(active?.status)" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" /></el-form-item>
        <el-form-item label="处理方式 / 剂量 / 特殊喂食等备注"><el-input v-model="procedureForm.notes" type="textarea" :rows="3" maxlength="10000" /></el-form-item>
      </el-form><template #footer><el-button @click="procedureOpen=false">取消</el-button><el-button type="primary" :loading="saving" @click="saveProcedure">保存记录</el-button></template>
    </el-dialog>
    </template>
  </div>
</template>

<script setup>
import { ref, shallowRef, reactive, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import BreedingHistory from '@/components/BreedingHistory.vue'
import EarChangeDialog from '@/components/EarChangeDialog.vue'
import { archiveName } from '@/utils/earChange'
import ColonyNotes from '@/components/ColonyNotes.vue'
import SourceRecords from '@/components/SourceRecords.vue'
import MouseArchiveRecords from '@/components/MouseArchiveRecords.vue'
import LitterBirthDialog from '@/components/LitterBirthDialog.vue'
import MouseIntakeDialog from '@/components/MouseIntakeDialog.vue'
import MouseGrid from '@/components/MouseGrid.vue'
import { notifyBreedingUpdated, withBreedingReview } from '@/utils/breedingReview'
import { STATUS_KINDS, FATE_KINDS, statusColor, statusTagStyle, noteColor } from '@/utils/mouseStatus'
import { cageTypeLabel, cageBadgeStyle, formatCageSelectLabel } from '@/utils/cageDisplay'
import api, { qiwulabApi } from '@/api'
import { GENOTYPE_TYPES, genotypeStyle } from '@/utils/genotypeColor'
import { useAuthStore } from '@/stores/auth'
import { useWorkPlanStore } from '@/stores/workPlan'
import { apiErrorMessage } from '@/utils/apiError'

const auth = useAuthStore(), route = useRoute(), router = useRouter()
const work = useWorkPlanStore()
const activeSheet = ref('mice'), advancedOpen = ref(false), detailTab = ref('info')
const advancedMounted = ref(false)
watch(advancedOpen, open => { if (open) advancedMounted.value = true })
const litterParentsLoading = ref(false), litterParentRows = shallowRef([])
const litterParentPage = ref(1), litterParentTotal = ref(0)
let parentRequest = 0, litterRequest = 0, housingRequest = 0
const actionsPinnedKey = `qiwulab-mice-actions-pinned-${auth.user?.username || 'user'}`
const actionsPinned = ref(localStorage.getItem(actionsPinnedKey) === 'true')
function toggleActionsPinned() {
  closeRowMenu()
  actionsPinned.value = !actionsPinned.value
  localStorage.setItem(actionsPinnedKey, String(actionsPinned.value))
}
const showStrainGate = ref(Boolean(auth.isAdmin && !route.query.cage_id && !route.query.strain && !route.query.owner_name))
const strainGateSearch = ref('')
const rowMenu = reactive({ open: false, type: '', row: null, left: 0, top: 0 })
let menuAnchor = null
function closeRowMenu() { rowMenu.open = false; rowMenu.row = null; menuAnchor = null }
function onWindowScroll(e) {
  if (!rowMenu.open) return
  if (e?.target && typeof e.target.closest === 'function' && e.target.closest('.shared-row-menu')) return
  // A scroll initiated before the click can arrive after the menu opens.
  const rect = menuAnchor?.element.getBoundingClientRect()
  if (menuAnchor?.element.isConnected && rect.left === menuAnchor.left && rect.top === menuAnchor.top) return
  closeRowMenu()
}
function openRowMenu(type, row, event) {
  if (rowMenu.open && rowMenu.type === type && rowMenu.row?.id === row.id) {
    closeRowMenu(); return
  }
  const rect = event.currentTarget.getBoundingClientRect()
  menuAnchor = { element: event.currentTarget, left: rect.left, top: rect.top }
  const menuW = type === 'all' ? 176 : 156
  const estH = type === 'status' ? 320 : type === 'all' ? 340 : 210
  const left = Math.min(Math.max(8, rect.left), window.innerWidth - menuW - 8)
  const top = rect.bottom + estH > window.innerHeight ? Math.max(8, rect.top - estH) : rect.bottom + 4
  Object.assign(rowMenu, { open: true, type, row, left, top })
}
function pickDirectAction(action) {
  const r = rowMenu.row; closeRowMenu()
  if (!r) return
  if (action === 'detail') openDetail(r)
  else if (action === 'move') openMoveDialog([r])
  else if (action === 'procedure') openProcedure(r)
}
function pickStatusMenu(kind) { const r = rowMenu.row; closeRowMenu(); if (r) openStatus(r, kind) }
function pickMarkMenu(cmd) { const r = rowMenu.row; closeRowMenu(); if (r) markCommand(r, cmd) }
function pickWorkMenu(kind) { const r = rowMenu.row; closeRowMenu(); if (r) work.add({ kind, cage_id: r.cage_id, mouse_ids: [r.id] }) }
const dueLitterCount = computed(() => shownLitters.value.filter(l => l.due_today && !l.tail_excluded).length)
function switchSheet(sheet) {
  if (activeSheet.value === sheet) return
  clearPicked()
  activeSheet.value = sheet
  if (sheet === 'litters') {
    loadLitters(false)
    loadLitterParents()
  }
}
function onBirthSaved() {
  activeSheet.value = 'litters'
  loadLitters()
  loadLitterParents()
  load()
}
async function loadLitterParents() {
  const request = ++parentRequest
  litterParentsLoading.value = true
  try {
    const res = await qiwulabApi.mouseTable({ ...tableQuery(), has_litters: true, page: litterParentPage.value, page_size: 50 })
    if (request !== parentRequest) return
    litterParentTotal.value = res.total
    const last = Math.max(1, Math.ceil(res.total / 50))
    if (litterParentPage.value > last) {
      litterParentPage.value = last
      return loadLitterParents()
    }
    litterParentRows.value = res.items || []
  } catch (e) {
    if (request === parentRequest) {
      litterParentRows.value = []
      litterParentTotal.value = 0
      ElMessage.error('亲本窝次总表加载失败')
    }
  } finally { if (request === parentRequest) litterParentsLoading.value = false }
}
const litterCandidates = reactive({ litters: [], tail_age_days: 21 })
const birthOpen = ref(false)
const birthCages = computed(() => cages.value.filter(c => (c.kind === '繁育笼' || c.has_breeding_mice) && canEdit(c)))
const options = reactive({ strains: [], people: [], my_strains: [] }), cages = shallowRef([]), racks = shallowRef([]), rooms = ref(['饲养区', '观察区']), rows = shallowRef([]), total = ref(0), loading = ref(false), saving = ref(false)
const intakeOpen = ref(false), intakeLitter = ref(null), togglingTail = ref(null)
const intakeCages = computed(() => cages.value.filter(canEdit))
const intakeStrains = computed(() => auth.isAdmin ? options.strains : options.my_strains)
function openIntake(litter = null) { intakeLitter.value = litter; intakeOpen.value = true }
function refreshAfterIntake() { filters.pending = false; page.value = 1; clearPicked(); window.dispatchEvent(new Event('work-plan-updated')) }

async function toggleLitterTail(row) {
  try {
    togglingTail.value = row.id
    if (!row.tail_excluded) await ElMessageBox.confirm('暂停后，这窝暂时不会出现在待剪尾队列。仍可以手动登记已经剪尾的小鼠，也可随后恢复提醒。', '暂停该窝剪尾提醒', { confirmButtonText: '暂停提醒', cancelButtonText: '取消' })
    await qiwulabApi.excludeLitter(row.id, !row.tail_excluded)
    await loadLitters()
    ElMessage.success(row.tail_excluded ? '已恢复剪尾提醒' : '已暂停剪尾提醒')
  } catch (e) { if (!['cancel', 'close'].includes(e)) ElMessage.error(apiErrorMessage(e, '剪尾提醒更新失败')) }
  finally { togglingTail.value = null }
}

const page = ref(1), pageSize = ref(50), agePreset = ref('all')
const defaults = () => ({ scope: auth.user?.role === 'researcher' ? 'mine' : 'all', lifecycle: 'alive', strain: '', responsible: '', cage_id: null, keyword: '', gender: '', min_days: null, max_days: null, pending: false, mark: '', has_litters: false, litter_keyword: '', mating_from: undefined, mating_to: undefined })
const filters = reactive(defaults())
const columnFilters = ref({})
watch(() => filters.scope, () => { columnFilters.value = {} }, { flush: 'sync' })
const strainChoices = computed(() => {
  const list = auth.isAdmin || filters.scope === 'all' ? (options.strains || []) : (options.my_strains || [])
  return [...list].sort(naturalCompare)
})
const strainStatsMap = computed(() => {
  const map = new Map()
  for (const s of options.strains || []) {
    map.set(s, { strain: s, mouseCount: 0, cageCount: 0, breedingCount: 0 })
  }
  for (const c of cages.value) {
    if (!c.strain) continue
    const stat = map.get(c.strain) || { strain: c.strain, mouseCount: 0, cageCount: 0, breedingCount: 0 }
    if (c.use_state === 'in_use') {
      stat.cageCount += 1
      stat.mouseCount += Number(c.mouse_count || 0)
      if (c.kind === '繁育笼' || c.cage_color_kind === 'breeding') stat.breedingCount += 1
    }
    map.set(c.strain, stat)
  }
  return map
})
const strainCards = computed(() => {
  return [...strainStatsMap.value.values()]
    .map(stat => {
      const managers = (options.strain_managers?.[stat.strain] || []).map(personName)
      return { ...stat, managersLabel: managers.length ? managers.join('、') : '未指派' }
    })
    .sort((a, b) => naturalCompare(a.strain, b.strain))
})
const filteredStrainCards = computed(() => {
  const q = strainGateSearch.value.trim().toLowerCase()
  if (!q) return strainCards.value
  return strainCards.value.filter(c => c.strain.toLowerCase().includes(q) || c.managersLabel.toLowerCase().includes(q))
})
const totalLiveAllStrains = computed(() => strainCards.value.reduce((acc, c) => acc + c.mouseCount, 0))
const totalActiveCages = computed(() => strainCards.value.reduce((acc, c) => acc + c.cageCount, 0))
const scopeLiveTotal = computed(() => strainChoices.value.reduce((acc, s) => acc + (strainStatsMap.value.get(s)?.mouseCount || 0), 0))
function switchStrain(strain) {
  columnFilters.value = {}
  filters.strain = strain
  filters.cage_id = null
  filters.responsible = ''
  litterParentPage.value = 1
  litterParentRows.value = []
  litterParentTotal.value = 0
  closeRowMenu()
  search()
}
function enterStrain(strain) {
  showStrainGate.value = false
  switchStrain(strain)
}
function pickStrain(strain) {
  if (filters.strain !== strain) switchStrain(strain)
}
const filteredCages = computed(() => {
  const list = cages.value.filter(c => (!filters.strain || c.strain === filters.strain) && (auth.isAdmin || filters.scope === 'all' || options.my_strains.includes(c.strain)))
  return [...list].sort((a, b) => naturalCompare(a.cage_code, b.cage_code))
})
const cageOptions = computed(() => filteredCages.value.map(c => ({ label: cageOptionText(c), value: c.id, cage: c })))
function cageOptionText(c) { return `${c.cage_code}（${cageTypeLabel(c)}）· ${c.room} · ${c.mouse_count}只` }
function cageLocationShort(c) {
  const r = racks.value.find(x => x.id === c.rack_id)
  return r && c.position !== null ? `${r.name} ${r.rows - Math.floor(c.position / r.columns)}${String.fromCharCode(65 + c.position % r.columns)}` : `${c.room}`
}
function rowCageTypeLabel(row) {
  if (row.cage_type_label) return row.cage_type_label
  const c = cageById.value.get(row.cage_id)
  return c ? cageTypeLabel(c) : ''
}
function rowCageBadgeStyle(row) {
  if (row.cage_color_kind) return cageBadgeStyle(row.cage_color_kind)
  const c = cageById.value.get(row.cage_id)
  return cageBadgeStyle(c || 'unknown')
}

const advancedCount = computed(() => {
  let n = 0
  if (filters.responsible) n++
  if (filters.gender) n++
  if (filters.min_days != null || filters.max_days != null) n++
  if (filters.pending) n++
  if (filters.mark) n++
  if (filters.has_litters) n++
  if (filters.litter_keyword) n++
  if (filters.mating_from || filters.mating_to) n++
  return n
})
const hasActiveFilters = computed(() => Boolean(filters.strain || filters.cage_id || filters.keyword || advancedCount.value || Object.keys(columnFilters.value).length))

function scopeChanged() {
  if (!auth.isAdmin && filters.scope === 'mine') {
    if (!strainChoices.value.includes(filters.strain)) filters.strain = ''
    const cage = cages.value.find(c => c.id === filters.cage_id)
    if (cage && !strainChoices.value.includes(cage.strain)) filters.cage_id = null
  }
  search()
}

const filterSummary = computed(() => [
  filters.scope === 'mine' ? '我的品系' : '全部可查看品系',
  { alive: '在笼小鼠', departed: '带出与死亡', missing: '下落不明', all: '全部档案' }[filters.lifecycle],
  filters.strain, filters.gender && ({ M: '雄鼠', F: '雌鼠', '未知': '性别未知' }[filters.gender]),
  filters.cage_id && `笼位 ${cages.value.find(c => c.id === filters.cage_id)?.cage_code || filters.cage_id}`,
  filters.responsible && `负责人 ${personName(filters.responsible)}`,
  (filters.min_days != null || filters.max_days != null) && `日龄 ${filters.min_days ?? 0}～${filters.max_days ?? '不限'}`,
  filters.pending && '待剪尾', filters.keyword && `搜索“${filters.keyword}”`, filters.mark && `标记 ${filters.mark === '__any__' ? '任意' : filters.mark}`,
  filters.has_litters && '有 Litter', filters.litter_keyword && `Litter“${filters.litter_keyword}”`,
  (filters.mating_from || filters.mating_to) && `交配 ${filters.mating_from || '不限'}～${filters.mating_to || '不限'}`,
  ...Object.entries(columnFilters.value).map(([key, values]) => `${columnLabel(key)}（${values.length} 项）`)
].filter(Boolean).join(' · '))

function columnLabel(key) { return { mouse_code: '鼠号', current_status: '状态' }[key] || columns.find(c => c.key === key)?.label || key.replace(/^gene:/, '') }
function applyValueFilter(key, values) {
  const updated = { ...columnFilters.value }
  if (values.length) updated[key] = values; else delete updated[key]
  columnFilters.value = updated
  search()
}

const shownLitters = computed(() => litterCandidates.litters.filter(l => (!filters.strain || l.strain === filters.strain) && (!filters.cage_id || l.cage_id === filters.cage_id) && (!filters.pending || (l.due_today && !l.tail_excluded)) && (!filters.gender || filters.gender === '未知') && (filters.min_days == null || l.age_days >= filters.min_days) && (filters.max_days == null || l.age_days <= filters.max_days) && (!filters.responsible || (options.strain_managers?.[l.strain] || []).includes(filters.responsible)) && (!filters.keyword || `${l.location} ${l.parents} ${l.strain}`.toLowerCase().includes(filters.keyword.toLowerCase()))))
let loadedScope = ''
async function loadLitters(force = true) {
  const scope = filters.scope
  if (!force && scope === loadedScope) return
  const id = ++litterRequest
  if (loadedScope !== scope) {
    loadedScope = ''
    litterCandidates.litters = []
  }
  try {
    const result = await qiwulabApi.workCandidates({ scope, include_excluded: true })
    if (id !== litterRequest || scope !== filters.scope) return
    loadedScope = scope
    litterCandidates.litters = result.litters || []
    litterCandidates.tail_age_days = result.tail_age_days
  } catch (e) {
    if (id !== litterRequest) return
    loadedScope = ''
    litterCandidates.litters = []
    ElMessage.error(apiErrorMessage(e, '整窝信息加载失败'))
  }
}
async function deleteLitter(row) {
  try {
    const label = `${row.cage_code || '未入笼'} · ${row.dob}出生 · 未编号${row.count ?? '若干'}只`
    const { value } = await ElMessageBox.prompt(`${label}。请说明为何删除这条整窝信息；如实际淘汰小鼠，请使用淘汰处理登记。`, '删除本窝信息', {
      inputType: 'textarea', inputPlaceholder: '例如：已分笼但原记录未关闭、重复录入、原始信息有误',
      inputValidator: v => !!v?.trim() && v.trim().length <= 2000 || '请填写1～2000字的删除原因', confirmButtonText: '下一步', cancelButtonText: '取消'
    })
    await ElMessageBox.confirm(`${label}\n删除原因：${value.trim()}\n确认后退出当前幼鼠列表，并撤下关联清单中的未完成项目。出生历史、原信息和删除原因会保留；已编号小鼠及已完成项目不变。`,
      '再次确认删除本窝信息', { type: 'warning', confirmButtonText: '确认删除并记录原因', cancelButtonText: '保留本窝', customStyle: { whiteSpace: 'pre-line' } })
    const result = await qiwulabApi.deleteLitter(row.id, { reason: value.trim(), confirmed: true, expected_count: row.total_count, expected_tagged_count: row.tagged_count })
    window.dispatchEvent(new Event('work-plan-updated'))
    if (work.plan) work.plan = await qiwulabApi.workPlan(work.plan.id)
    ElMessage.success(`已删除本窝信息并记录原因${result.withdrawn_items ? '，已撤下' + result.withdrawn_items + '项未完成任务' : ''}`)
  } catch (e) { if (!['cancel', 'close'].includes(e)) ElMessage.error(e.response?.data?.detail || '删除失败，请刷新后重试') }
}
async function editQuantity(row) { try { const { value } = await ElMessageBox.prompt('输入整窝实际总数（包含已编号个体）', '补实际数量', { inputValue: row.total_count?.toString() || '', inputPattern: /^([1-9]\d?|100)$/, inputErrorMessage: '请输入1～100' }); await qiwulabApi.litterQuantity(row.id, { count: Number(value), expected_count: row.total_count, expected_tagged_count: row.tagged_count }); window.dispatchEvent(new Event('work-plan-updated')); if (work.plan) work.plan = await qiwulabApi.workPlan(work.plan.id) } catch (e) { if (!['cancel', 'close'].includes(e)) ElMessage.error(e.response?.data?.detail || '数量保存失败') } }

const columns = [{ key: 'strain', label: '品系' }, { key: 'gender', label: '性别' }, { key: 'gene_results', label: '基因型' }, { key: 'dob', label: '出生日期' }, { key: 'age_days', label: '日龄' }, { key: 'age_weeks', label: '周龄' }, { key: 'generation', label: '代数' }, { key: 'cage_code', label: '笼号' }, { key: 'room', label: '房间' }, { key: 'status', label: '去留' }, { key: 'responsible', label: '负责人' }, { key: 'parents', label: '亲本' }, { key: 'purpose', label: '用途' }, { key: 'mating_date', label: '交配日期' }, { key: 'breeding_litters', label: 'Litter 窝次' }, { key: 'notes', label: '最新备注' }]
const storageKey = `qiwulab-mice-columns-v2-${auth.user?.username || 'user'}`
const colWidthKey = `qiwulab-mice-colwidths-${auth.user?.username || 'user'}`
const initialColumns = ['strain', 'gender', 'dob', 'age_days', 'generation', 'cage_code', 'status', 'responsible', 'gene_results', 'mating_date', 'notes']
const DEFAULT_COL_WIDTHS = {
  mouse_code: 168, current_status: 142, strain: 96, gender: 74, dob: 102, age_days: 68, age_weeks: 68,
  generation: 72, cage_code: 158, room: 86, status: 84, responsible: 96, parents: 165, purpose: 120,
  mating_date: 104, breeding_litters: 210, notes: 240,
}
let stored; try { stored = JSON.parse(localStorage.getItem(storageKey)) } catch {}
const visibleColumns = ref(Array.isArray(stored) ? stored : initialColumns)
let storedWidths; try { storedWidths = JSON.parse(localStorage.getItem(colWidthKey)) } catch {}
const customWidths = reactive(storedWidths && typeof storedWidths === 'object' ? storedWidths : {})
function colWidth(key, fallback = 110) { return customWidths[key] || DEFAULT_COL_WIDTHS[key] || fallback }
function onColResize(key, newWidth) {
  customWidths[key] = Math.max(60, Math.round(newWidth))
  localStorage.setItem(colWidthKey, JSON.stringify(customWidths))
}
function resetColumnWidths() {
  for (const k of Object.keys(customWidths)) delete customWidths[k]
  localStorage.removeItem(colWidthKey)
  ElMessage.success('列宽已恢复默认')
}
const shownColumns = computed(() => columns.filter(c => visibleColumns.value.includes(c.key)))
const geneColumns = ref(['基因1', '基因2'])
const gridColumns = computed(() => {
  const result = []
  function add(key, label, min, gene) {
    const width = Number(colWidth(key, gene ? 96 : 110))
    result.push({ key, label, min, gene, width: Number.isFinite(width) ? Math.max(min, width) : min })
  }
  add('mouse_code', '鼠号', 105)
  add('current_status', '状态', 96)
  for (const col of shownColumns.value) {
    if (col.key === 'gene_results') {
      for (const gene of geneColumns.value) add('gene:' + gene, gene, 72, gene)
    } else add(col.key, col.label, 68)
  }
  return result
})

// Requirement #5 fix: Once named gene_results exist on a mouse (e.g. after 309 -> 410 strain transfer),
// never borrow positional genotype_1/genotype_2 from a different strain's gene order!
function geneValue(row, gene) {
  const results = row.gene_results || {}
  const value = results[gene]
  if (value !== undefined && value !== null && value !== '') return value
  if (Object.values(results).some(v => v !== undefined && v !== null && v !== '')) return '—'
  const configured = options.settings?.strain_genes?.[row.strain]
  const names = configured?.length ? configured : ['基因1', '基因2']
  const index = names.indexOf(gene)
  return (index === 0 ? row.genotype_1 : index === 1 ? row.genotype_2 : null) || '—'
}

watch(visibleColumns, v => localStorage.setItem(storageKey, JSON.stringify(v)), { deep: true })
const expanded = ref(false)
const exitExpanded = e => { if (e.key === 'Escape') { expanded.value = false; closeRowMenu() } }
function personName(username) { return options.people.find(p => p.username === username)?.name || username || '未分配' }
function primaryRetirement(row) { return row.parent_retirements?.find(e => e.label === '去雄') || row.parent_retirements?.[0] }
function display(row, key) { if (key === 'parents' && row.parents_display) return row.parents_display; if (key === 'breeding_litters') return (row.breeding_litters || []).map(l => `${l.label} ${l.birth_date || ''} (${l.male_count != null && l.female_count != null ? l.male_count + 'M' + l.female_count + 'F' : (l.total_count ?? '若干') + '只'})`).join('；') || '—'; if (key === 'gender') return { M: '♂ 雄', F: '♀ 雌' }[row[key]] || '未知'; if (key === 'responsible') return personName(row[key]); if (key === 'gene_results') return Object.entries(row.gene_results || {}).filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`).join(' · ') || [row.genotype_1, row.genotype_2].filter(Boolean).join(' / ') || '—'; return row[key] ?? '—' }

// ---- batch & direct move
const picked = ref([]), batchOpen = ref(false)
const collectGel = ref(false), openingGel = ref(false)
async function startGel() {
  if (openingGel.value || !picked.value.length) return
  if (picked.value.length > 500) return ElMessage.warning('每次最多选择500只小鼠')
  openingGel.value = true
  try {
    const board = await qiwulabApi.startGelBoard(picked.value.map(({id, mouse_code, strain}) => ({id, mouse_code, strain})))
    await router.push('/genotypes/board/' + board.id)
  } catch (e) { ElMessage.error(apiErrorMessage(e, '创建画板失败，已保留勾选')) }
  finally { openingGel.value = false }
}
const batchReview = reactive({ plan: null, targets: [], kind: '', mode: '淘汰', label: '', text: '' })
const emptySplit = (room = '饲养区') => ({ mode: 'existing', target_cage_id: null, cage_code: '', room, rack_id: null, coordinate: '', gender: '未知', created_id: null })
const splitForm = reactive(emptySplit())
function canBatch(row) { return canEdit(row) && !row.identity_pending && !!row.cage_id && !['死亡', '下落不明', '出笼'].includes(row.status) }
function clearPicked() { picked.value = []; collectGel.value = false }
const pickedSummary = computed(() => { const m = picked.value.filter(x => x.gender === 'M').length, f = picked.value.filter(x => x.gender === 'F').length; return `♂${m} ♀${f} · ${new Set(picked.value.map(x => x.cage_id)).size} 笼` })
const cageById = computed(() => new Map(cages.value.map(c => [c.id, c])))

// Direct Move Dialog (Requirement #1)
const moveReasonPresets = ['自行调整笼位', '合笼配对', '分笼扩繁', '笼内数量过多分笼', '同性合笼合并', '转入观察区']
const chinaDate = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' })
const shanghaiToday = () => chinaDate.format(new Date())
const afterLabToday = date => {
  const day = [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(n => String(n).padStart(2, '0')).join('-')
  return day > shanghaiToday()
}
const moveForm = reactive({ open: false, targets: [], target_cage_id: null, on_date: shanghaiToday(), reason: '' })
const moveTargetCages = computed(() => {
  const strain = moveForm.targets[0]?.strain
  const sources = new Set(moveForm.targets.map(m => m.cage_id))
  return cages.value.filter(c => c.strain === strain && !c.reserved && !sources.has(c.id)).sort((a, b) => naturalCompare(a.cage_code, b.cage_code))
})
function expectedSources(targets) {
  return Object.fromEntries(targets.map(m => [m.id, { cage_id: m.cage_id ?? null, updated_at: m.updated_at || '' }]))
}
function openMoveDialog(targets) {
  if (!targets.length) return
  if (targets.length > 200) return ElMessage.warning('每次最多直接换笼 200 只，请分批操作')
  if (new Set(targets.map(m => m.strain)).size > 1) return ElMessage.warning('直接换笼只能选择同一品系的小鼠；跨品系请使用「品系间移交」')
  Object.assign(moveForm, { open: true, targets: targets.map(m => ({ ...m })), target_cage_id: null, on_date: shanghaiToday(), reason: '' })
}
async function confirmMove() {
  if (!moveForm.target_cage_id) return ElMessage.warning('请选择目标笼位')
  if (!moveForm.reason.trim()) return ElMessage.warning('请填写换笼原因（将自动写入备注）')
  saving.value = true
  try {
    const res = await withBreedingReview(breeding_review => qiwulabApi.batchMoveMice({
      mouse_ids: moveForm.targets.map(m => m.id),
      expected_sources: expectedSources(moveForm.targets),
      target_cage_id: moveForm.target_cage_id,
      reason: moveForm.reason.trim(),
      on_date: moveForm.on_date,
      breeding_review,
    }))
    moveForm.open = false
    if (moveForm.targets.length > 1) clearPicked()
    notifyBreedingUpdated()
    window.dispatchEvent(new Event('work-plan-updated'))
    ElMessage.success(`已将 ${res.moved} 只小鼠移至 ${res.target_cage_code}，换笼原因已写入备注`)
  } catch (e) {
    if (!['cancel', 'close'].includes(e)) ElMessage.error(e.response?.data?.detail || '更换笼位失败')
  } finally { saving.value = false }
}

async function batchToggleTailExclusion(excluded) {
  if (!picked.value.length) return
  saving.value = true
  try {
    const expected_versions = Object.fromEntries(picked.value.map(m => [m.id, m.updated_at || '']))
    const res = await qiwulabApi.batchTailExclusion({ mouse_ids: picked.value.map(m => m.id), excluded, expected_versions })
    clearPicked()
    window.dispatchEvent(new Event('work-plan-updated'))
    ElMessage.success(excluded ? `已将 ${res.updated} 只小鼠排除待剪尾提醒` : `已恢复 ${res.updated} 只小鼠的待剪尾提醒`)
  } catch (e) { ElMessage.error(e.response?.data?.detail || '操作失败') }
  finally { saving.value = false }
}

const batchGroups = computed(() => {
  const groups = new Map()
  for (const m of batchReview.targets) {
    const id = cageById.value.get(m.cage_id)?.work_building_id
    if (!groups.has(id)) groups.set(id, { id, label: batchReview.plan?.buildings.find(b => b.id === id)?.label || '待核对楼栋', cages: new Map() })
    const cageCodes = groups.get(id).cages
    if (!cageCodes.has(m.cage_code)) cageCodes.set(m.cage_code, [])
    cageCodes.get(m.cage_code).push(m.mouse_code)
  }
  return [...groups.values()]
})
const splitTargets = computed(() => {
  const sourceIds = new Set(batchReview.targets.map(m => m.cage_id)), strain = batchReview.targets[0]?.strain
  return cages.value.filter(c => c.strain === strain && !sourceIds.has(c.id) &&
    (!c.reserved || (!c.reserved_for_transfer && c.reservation_plan_ids?.length && c.reservation_plan_ids.every(id => id === work.plan?.id)))).sort((a, b) => naturalCompare(a.cage_code, b.cage_code))
})
function cageLabel(c) { return formatCageSelectLabel(c, racks.value) }
function cageSelectOption(cage) { return { label: cageLabel(cage), value: cage.id, cage } }
const recordCageOptions = computed(() => cages.value.filter(c =>
  c.strain === active.value?.strain && (!c.reserved || c.id === active.value?.cage_id)).map(cageSelectOption))
const moveCageOptions = computed(() => moveTargetCages.value.map(cageSelectOption))
const splitCageOptions = computed(() => splitTargets.value.map(cageSelectOption))
function activePlan() {
  const plan = work.plan
  if (!plan || plan.archived || plan.status_data?.processing?.at) { ElMessage.warning('请先在右侧“待处理项目”新建或选择一份未完成的清单'); work.open = true; return null }
  return plan
}
function batchAdd(kind, mode = '淘汰') {
  if (!picked.value.length) return
  if (picked.value.length > 300) return ElMessage.warning('每次最多加入 300 只，请分批操作')
  if (kind === 'split' && new Set(picked.value.map(m => m.strain)).size > 1) return ElMessage.warning('分笼只能选择同一品系的小鼠')
  const plan = activePlan(); if (!plan) return
  Object.assign(batchReview, { plan, targets: picked.value.map(m => ({ ...m })), kind, mode, label: kind === 'cull' ? mode : { tail: '剪尾', feedback: '反馈', split: '分笼' }[kind], text: kind === 'feedback' ? '小鼠数量和状况' : '' })
  Object.assign(splitForm, emptySplit(batchGroups.value.every(g => g.id === 'observation') ? '观察区' : '饲养区'))
  batchOpen.value = true
}
async function batchSplitTarget() {
  if (splitForm.mode === 'existing') {
    if (!splitForm.target_cage_id) throw Error('请选择目标笼位')
    return splitForm.target_cage_id
  }
  if (!splitForm.cage_code.trim()) throw Error('请填写新笼号')
  const coordinate = splitForm.coordinate.trim().toUpperCase()
  const r = coordinate ? racks.value.find(r => r.id === splitForm.rack_id) : null
  let position = null
  if (coordinate) {
    const m = coordinate.match(/^(\d{1,2})([A-T])$/)
    if (!r || !m || Number(m[1]) < 1 || Number(m[1]) > r.rows || m[2].charCodeAt(0) - 65 >= r.columns) throw Error('请填写有效笼架坐标')
    position = (r.rows - Number(m[1])) * r.columns + m[2].charCodeAt(0) - 65
  }
  const created = await qiwulabApi.cage(0, { cage_code: splitForm.cage_code.trim(), room: splitForm.room, rack_id: r?.id || null, position, strain: batchReview.targets[0].strain, gender: splitForm.gender, kind: '同性笼', treatment: '' })
  Object.assign(splitForm, { mode: 'existing', target_cage_id: created.id, created_id: created.id })
  await reloadHousing()
  return created.id
}
async function confirmBatch() {
  if (saving.value) return
  const plan = batchReview.plan
  if (work.plan?.id !== plan.id || work.plan.version !== plan.version) return ElMessage.warning('当前清单已变化，请关闭窗口后重新确认')
  saving.value = true
  try {
    const { kind, mode, text, targets } = batchReview
    const body = { kind, cull_mode: mode, text: text.trim() || (kind === 'feedback' ? '小鼠数量和状况' : ''), version: plan.version,
      mouse_ids: targets.map(m => m.id), expected_sources: expectedSources(targets) }
    if (kind === 'split') {
      body.target_cage_id = await batchSplitTarget()
      body.target_new = body.target_cage_id === splitForm.created_id
      body.gender = splitForm.gender
    }
    const updated = await qiwulabApi.addWorkItems(plan.id, body)
    const added = updated.items.slice(plan.items.length)
    const destinations = updated.buildings.filter(b => added.some(i => i.building_id === b.id))
    work.plan = updated
    if (destinations.length === 1) work.buildingId = destinations[0].id
    batchOpen.value = false
    clearPicked()
    window.dispatchEvent(new Event('work-plan-updated'))
    ElMessage.success(`已加入${destinations.map(b => b.label).join('、') || '处理清单'}`)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '加入失败')
    if (e.response?.status === 409) {
      try { if (work.plan?.id === plan.id) batchReview.plan = work.plan = await qiwulabApi.workPlan(plan.id) } catch {}
    }
  } finally { saving.value = false }
}

function canEdit(row) { return auth.canManageLab && (auth.isAdmin || (options.strain_managers?.[row.strain] || []).includes(auth.user.username)) }
let requestId = 0
function tableQuery() {
  return {
    ...filters, sort: sortMode.value, mating_from: filters.mating_from || undefined, mating_to: filters.mating_to || undefined,
    cage_id: filters.cage_id || undefined, min_days: filters.min_days ?? undefined, max_days: filters.max_days ?? undefined, column_filters: columnFilters.value
  }
}
function loadColumnOptions(key, search, offset) { return qiwulabApi.mouseTable({ ...tableQuery(), column_options: { key, search, offset } }) }
async function load() {
  const id = ++requestId
  loading.value = true
  try {
    const res = await qiwulabApi.mouseTable({ ...tableQuery(), page: page.value, page_size: pageSize.value })
    if (id !== requestId) return
    total.value = res.total
    const last = Math.max(1, Math.ceil(res.total / pageSize.value))
    if (page.value > last) {
      page.value = last
      return load()
    }
    rows.value = res.items
    geneColumns.value = res.gene_columns
  } catch (e) {
    if (id !== requestId) return
    rows.value = []
    total.value = 0
    ElMessage.error(apiErrorMessage(e, '加载失败'))
  } finally { if (id === requestId) loading.value = false }
}
async function reloadHousing() {
  const id = ++housingRequest
  try {
    const h = await qiwulabApi.housing()
    if (id !== housingRequest) return
    cages.value = h.cages
    racks.value = h.racks
    rooms.value = h.rooms || rooms.value
  } catch (e) { if (id === housingRequest) ElMessage.error(apiErrorMessage(e, '笼位加载失败')) }
}
function search() {
  if (!collectGel.value) clearPicked()
  page.value = 1
  litterParentPage.value = 1
  load()
  loadLitters(false)
  if (activeSheet.value === 'litters') loadLitterParents()
}
function lifecycleChanged() { if (['departed', 'missing'].includes(filters.lifecycle)) { filters.cage_id = null; filters.pending = false } search() }
function reset() { columnFilters.value = {}; Object.assign(filters, defaults()); agePreset.value = 'all'; search() }
function setAge() { const range = { all: [null, null], newborn: [0, 20], young: [21, 55], adult: [56, null] }[agePreset.value];[filters.min_days, filters.max_days] = range; search() }

// ---- Detail Drawer (Direct Inline Edit!)
const active = ref(null), detailOpen = ref(false), procedureOpen = ref(false), history = ref([])
const voidForm = reactive({ open: false, loading: false, saving: false, id: null, preview: null, release: null, reason: '', code: '', error: '' })
const canSubmitVoid = computed(() => voidForm.preview && !voidForm.loading && typeof voidForm.release === 'boolean'
  && !(voidForm.release && voidForm.preview.release_conflicts.length) && voidForm.reason.trim() && voidForm.code.trim() === voidForm.preview.mouse_code)
async function openVoidEntry(mouse) {
  Object.assign(voidForm, { open: true, loading: true, id: mouse.id, preview: null, release: null, reason: '', code: '', error: '' })
  try {
    const preview = await qiwulabApi.previewMouseVoid(mouse.id)
    if (voidForm.id === mouse.id) voidForm.preview = preview
  } catch (e) { if (voidForm.id === mouse.id) voidForm.error = e.response?.data?.detail || '档案核对失败' }
  finally { if (voidForm.id === mouse.id) voidForm.loading = false }
}
async function saveVoidEntry() {
  if (!canSubmitVoid.value || voidForm.saving) return
  voidForm.saving = true; voidForm.error = ''
  try {
    const result = await qiwulabApi.voidMouseEntry(voidForm.id, {
      confirmed_code: voidForm.code.trim(), reason: voidForm.reason.trim(),
      release_ear_tag: voidForm.release, inspection_id: voidForm.preview.inspection_id
    })
    voidForm.open = false; detailOpen.value = false; active.value = null; clearPicked(); page.value = 1
    window.dispatchEvent(new Event('work-plan-updated'))
    ElMessage.success(`${result.mouse_code} 已作废，${result.released ? '耳标已释放' : '耳标已保留'}`)
  } catch (e) { voidForm.error = e.response?.data?.detail || '作废失败' }
  finally { voidForm.saving = false }
}

const earOpen = ref(false)
function earSaved({ mouse }) {
  if (active.value?.id === mouse.id) {
    Object.assign(active.value, mouse)
    // Other unsaved drawer fields belong to the user's current editing session.
    recordForm.mouse_code = mouse.mouse_code
    recordForm.expected_updated_at = mouse.updated_at
    archiveVersion.value++
  }
  clearPicked() // The shared work-plan-updated event refreshes the list and litter panel.
}

const recordForm = reactive({ expected_updated_at: '', mouse_code: '', gender: '未知', dob: null, parents: '', cage_id: null, generation: '', notes: '', cage_change_reason: '' })
const profileForm = reactive({ responsible: '', generation: '', tail_excluded: false, tail_sampled_at: null })
const procedureForm = reactive({ purpose: '', treatment_at: null, removed_at: null, notes: '' })
const detailGenes = computed(() => [...new Set([...(options.settings?.strain_genes?.[active.value?.strain] || ['基因1', '基因2']), ...Object.keys(active.value?.gene_results || {})])])
const palette = computed(() => [...new Set(['#DC2626', '#EA580C', '#16A34A', '#2563EB', '#7C3AED', ...(options.mark_palette || []).map(noteColor)])])
const cageChangedInDrawer = computed(() => active.value && recordForm.cage_id !== (active.value.cage_id ?? null))

function syncDetailForms(row) {
  Object.assign(recordForm, {
    expected_updated_at: row.updated_at || '', mouse_code: row.mouse_code, gender: row.gender || '未知',
    dob: row.dob || null, parents: row.parents || '', cage_id: row.cage_id ?? null,
    generation: row.generation || '', notes: row.notes || '', cage_change_reason: ''
  })
  Object.assign(profileForm, {
    responsible: row.responsible || '', generation: row.generation || '',
    tail_excluded: row.tail_excluded, tail_sampled_at: row.tail_sampled_at
  })
}

let historyRequest = 0
async function loadHistory(id) {
  const request = ++historyRequest
  try {
    const result = await qiwulabApi.procedures(id)
    if (request === historyRequest && active.value?.id === id) history.value = result
  } catch {
    if (request === historyRequest) ElMessage.error('处理历史加载失败')
  }
}
watch(detailTab, tab => {
  if (tab === 'notes' && active.value) loadHistory(active.value.id)
})

async function openDetail(row, tab = 'info') {
  historyRequest++
  const alreadyOnNotes = detailTab.value === 'notes'
  active.value = row
  detailTab.value = tab
  syncDetailForms(row)
  history.value = []
  detailOpen.value = true
  if (tab === 'notes' && alreadyOnNotes) await loadHistory(row.id)
}

async function saveAllDetail() {
  if (saving.value) return
  if (cageChangedInDrawer.value && !recordForm.cage_change_reason.trim()) {
    return ElMessage.warning('更换笼位时请填写换笼原因（将自动写入备注）')
  }
  saving.value = true
  const target = active.value
  try {
    const previousCage = target.cage_id ?? null
    const data = { ...recordForm }
    const profile = {}
    if (profileForm.tail_excluded !== target.tail_excluded) profile.tail_excluded = profileForm.tail_excluded
    if (profileForm.tail_sampled_at !== target.tail_sampled_at) profile.tail_sampled_at = profileForm.tail_sampled_at || null
    if (auth.isAdmin && profileForm.responsible !== (target.responsible || '')) profile.responsible = profileForm.responsible || ''
    if (Object.keys(profile).length) data.profile = profile
    const updated = await withBreedingReview(breeding_review => api.put(`/qiwulab/mice/${target.id}/record`, { ...data, breeding_review }))
    Object.assign(target, updated)
    if (active.value?.id === target.id) syncDetailForms(target)
    archiveVersion.value++
    notifyBreedingUpdated()
    window.dispatchEvent(new Event('work-plan-updated'))
    ElMessage.success(data.cage_id !== previousCage ? '档案已保存，换笼原因已写入备注' : '档案已保存')
    if (updated.ear_tag_notice) ElMessage.warning({ message: updated.ear_tag_notice, duration: 8500, showClose: true })
  } catch (e) { if (!['cancel', 'close'].includes(e)) ElMessage.error(e.response?.data?.detail || '保存失败') }
  finally { saving.value = false }
}

function openProcedure(row) { active.value = row; Object.assign(procedureForm, { purpose: row.purpose || '', treatment_at: null, removed_at: null, notes: '' }); procedureOpen.value = true }
async function recordFate(status) {
  const target = active.value
  try {
    const result = await ElMessageBox.prompt(`将 ${target.mouse_code} 登记为${status}并解除当前笼位关联。请填写实际原因。`, '登记小鼠去留', { inputValidator: v => !!v?.trim() || '请填写原因', confirmButtonText: '确认登记', cancelButtonText: '取消' })
    await withBreedingReview(breeding_review => qiwulabApi.fate(target.id, { status, expected_status: target.status, expected_updated_at: target.updated_at, notes: result.value, breeding_review }))
    detailOpen.value = false; notifyBreedingUpdated(); window.dispatchEvent(new Event('work-plan-updated')); ElMessage.success('去留已登记')
  } catch (e) { if (!['cancel', 'close'].includes(e)) ElMessage.error(e.response?.data?.detail || '登记失败') }
}
async function saveProcedure() {
  saving.value = true
  const { id } = active.value, data = { ...procedureForm, expected_updated_at: active.value.updated_at }
  try {
    await withBreedingReview(breeding_review => qiwulabApi.addProcedure(id, { ...data, breeding_review }))
    procedureOpen.value = false
    if (detailOpen.value && active.value?.id === id) detailOpen.value = false
    if (data.removed_at) {
      notifyBreedingUpdated()
      window.dispatchEvent(new Event('work-plan-updated'))
    } else await load()
    ElMessage.success('记录已保存')
  } catch (e) { if (!['cancel', 'close'].includes(e)) ElMessage.error(e.response?.data?.detail || '保存失败') }
  finally { saving.value = false }
}

const sortOptions = [{ value: 'housing', label: '繁殖笼亲本优先' }, { value: 'code', label: '鼠号（升序 小→大）' }, { value: 'code_desc', label: '鼠号（降序 大→小）' }, { value: 'dob_desc', label: '出生日期（新→旧）' }, { value: 'dob', label: '出生日期（旧→新）' }, { value: 'recent', label: '最近录入' }]
const mouseCodeSortDir = computed(() => sortMode.value === 'code' ? 'asc' : sortMode.value === 'code_desc' ? 'desc' : '')
function applyMouseCodeSort(dir) {
  sortMode.value = dir === 'asc' ? 'code' : dir === 'desc' ? 'code_desc' : 'housing'
  saveSort()
}
const prefKey = name => `qiwulab-${name}-${auth.user?.username || 'user'}`
function readPref(name, fallback) { try { return JSON.parse(localStorage.getItem(prefKey(name))) ?? fallback } catch { return fallback } }
const sortMode = ref(readPref('mice-sort', 'housing'))
function saveSort() { localStorage.setItem(prefKey('mice-sort'), JSON.stringify(sortMode.value)); search() }
const litterSort = readPref('litter-sort', { prop: 'dob', order: 'ascending' })
function saveLitterSort({ prop, order }) { localStorage.setItem(prefKey('litter-sort'), JSON.stringify(order ? { prop, order } : { prop: 'dob', order: 'ascending' })) }
const geneColors = ref(readPref('gene-colors', true))
function saveGeneColors() { localStorage.setItem(prefKey('gene-colors'), JSON.stringify(geneColors.value)) }

const markPresets = computed(() => options.mark_presets || [])
const markLabels = computed(() => [...new Set([...(options.mark_presets || []).map(p => p.label), ...(options.mark_labels || [])])])
const markOpen = ref(false), markTargets = ref([]), markForm = reactive({ label: '', color: '#16A34A', note: '' })
const pickedMarkOptions = computed(() => {
  const byLabel = new Map()
  for (const row of picked.value) {
    for (const m of row.marks || []) {
      const entry = byLabel.get(m.label) || { label: m.label, color: m.color, count: 0 }
      entry.count += 1
      byLabel.set(m.label, entry)
    }
  }
  return [...byLabel.values()]
})
function markCellStyle({ row, columnIndex }) {
  const list = row.marks
  if (!list?.length) return null
  const m = list[list.length - 1]
  const c = noteColor(m.color)
  return columnIndex === 0 ? { background: `color-mix(in srgb, ${c} 16%, #fff)`, boxShadow: `inset 4px 0 0 ${c}` } : { background: `color-mix(in srgb, ${c} 9%, #fff)` }
}
function openMark(targets, preset) { markTargets.value = [...targets]; Object.assign(markForm, { label: preset?.label || '', color: noteColor(preset?.color || 'green'), note: '' }); markOpen.value = true }
function pickPreset(label) { const p = markPresets.value.find(x => x.label === label); if (p) markForm.color = noteColor(p.color) }
async function saveMark() {
  if (!markForm.label.trim()) return ElMessage.warning('请填写标记名称')
  saving.value = true
  try {
    const r = await qiwulabApi.addMarks({ mouse_ids: markTargets.value.map(m => m.id), ...markForm })
    markOpen.value = false
    if (markTargets.value.length > 1) clearPicked()
    Object.assign(options, await qiwulabApi.options())
    await load()
    const parts = []
    if (r.added) parts.push(`已添加 ${r.added} 只`)
    if (r.updated) parts.push(`已更新 ${r.updated} 只颜色/备注`)
    if (r.skipped) parts.push(`${r.skipped} 只无变化`)
    ElMessage.success(parts.join('，') || '标记已保存')
  } catch (e) { ElMessage.error(e.response?.data?.detail || '标记失败') } finally { saving.value = false }
}
async function batchCancelMarks(label) {
  if (!picked.value.length) return
  const desc = label ? `「${label}」标记` : '全部标记'
  try {
    await ElMessageBox.confirm(`确认取消所选 ${picked.value.length} 只小鼠的${desc}？`, '批量取消标记', { confirmButtonText: '确认取消', cancelButtonText: '保留', type: 'warning' })
  } catch { return }
  saving.value = true
  try {
    const r = await qiwulabApi.batchRemoveMarks({ mouse_ids: picked.value.map(m => m.id), label: label || null })
    clearPicked()
    Object.assign(options, await qiwulabApi.options())
    await load()
    const msg = r.removed ? `已取消 ${r.removed} 条标记` : '没有可取消的标记'
    ElMessage.success(r.skipped_permission ? `${msg}（${r.skipped_permission} 条无权限取消）` : msg)
  } catch (e) { ElMessage.error(e.response?.data?.detail || '批量取消失败') } finally { saving.value = false }
}
async function markCommand(row, c) {
  if (c.add) return openMark([row], c.add)
  if (c.custom) return openMark([row])
  if (c.remove) { try { await ElMessageBox.confirm(`取消 ${row.mouse_code} 的「${c.remove.label}」标记？`, '取消标记'); await qiwulabApi.removeMark(c.remove.id); await load(); ElMessage.success('已取消标记') } catch (e) { if (!['cancel', 'close'].includes(e)) ElMessage.error(e.response?.data?.detail || '取消失败') } }
}
const collator = new Intl.Collator('zh-CN', { numeric: true, sensitivity: 'base' })
const naturalCompare = (a, b) => collator.compare(a || '', b || '')

const statusKinds = STATUS_KINDS, statusOpen = ref(false), statusTarget = ref(null), archiveVersion = ref(0)
const statusForm = reactive({ kind: '', on_date: '', note: '' })
const statusInput = ref(null)
const recentStatuses = computed(() => options.recent_status_kinds || [])
const statusLength = computed(() => Array.from(statusForm.kind.trim()).length)
const statusTooLong = computed(() => statusLength.value > 32)
function focusStatusInput() {
  if (!statusForm.kind) statusInput.value?.focus()
}
function selectPresetText(event) {
  if (statusKinds.includes(statusForm.kind)) event.target.select()
}
function chooseStatus(kind) {
  if (saving.value) return
  if (kind) {
    statusForm.kind = kind
    return
  }
  if (statusKinds.includes(selectedKind.value)) statusForm.kind = ''
  statusInput.value?.focus()
  statusInput.value?.select()
}
function rememberCustomStatus(kind) {
  if (!statusKinds.includes(kind)) {
    options.recent_status_kinds = [kind, ...recentStatuses.value.filter(item => item !== kind)].slice(0, 8)
  }
}
const statusTargets = ref([])
const isBatchStatus = computed(() => statusTargets.value.length > 0)
const selectedKind = computed(() => {
  const kind = statusForm.kind?.trim() || ''
  return kind.toLowerCase() === 'anlesi' ? '安乐死' : kind
})
const isFate = computed(() => FATE_KINDS.includes(selectedKind.value))
function canSetStatus(row) { return canEdit(row) && !row.identity_pending && !['死亡', '下落不明', '出笼'].includes(row.status) }
function statusTitle(row) { const s = row.current_status; return s ? `${s.kind}${s.on_date ? ' · ' + s.on_date : ''}${s.source === 'import' ? '（表格导入）' : s.source === 'breeding' ? '（繁育状态）' : s.author ? '（' + personName(s.author) + '）' : ''}${s.note && s.source !== 'import' ? '\n' + s.note : ''}` : '' }
function openStatus(row, kind) {
  statusTargets.value = []
  statusTarget.value = row
  Object.assign(statusForm, { kind, on_date: shanghaiToday(), note: '' })
  statusOpen.value = true
}
function openBatchStatus() {
  if (!picked.value.length || !picked.value.every(canSetStatus)) return ElMessage.warning('请重新勾选可编辑的在笼小鼠')
  if (picked.value.length > 500) return ElMessage.warning('每次最多设置 500 只，请分批勾选')
  openStatus(null, '')
  // Keep the exact records and versions the user reviewed, even if the table refreshes.
  statusTargets.value = picked.value.map(({ id, mouse_code, strain, cage_id, status, updated_at, current_status }) =>
    ({ id, mouse_code, strain, cage_id, status, updated_at: updated_at || '', current_status: current_status && { ...current_status } }))
}
async function saveStatus() {
  if (saving.value) return
  const kind = selectedKind.value
  if (!kind || statusTooLong.value) return ElMessage.warning('请选择或填写 32 个字以内的状态')
  if (!statusForm.on_date) return ElMessage.warning('请填写状态日期')
  if (isFate.value && !statusForm.note.trim()) return ElMessage.warning('登记' + kind + '需要填写原因')
  saving.value = true
  try {
    const data = { ...statusForm, kind }
    let message = '状态已更新'
    if (isBatchStatus.value) {
      const targets = statusTargets.value.map(({ current_status, ...row }) => ({ ...row, current_event_id: current_status?.id ?? null }))
      const confirm_departure = isFate.value
      if (confirm_departure) {
        await ElMessageBox.confirm('将为 ' + targets.length + ' 只小鼠登记“' + kind + '”并解除笼位关联，确认继续？', '核对批量去留', {
          type: 'warning', confirmButtonText: '确认登记', cancelButtonText: '返回核对', closeOnClickModal: false,
        })
      }
      const result = await withBreedingReview(breeding_review =>
        qiwulabApi.batchMouseStatus({ ...data, targets, confirm_departure, breeding_review }))
      rememberCustomStatus(result.kind)
      clearPicked()
      message = '已为 ' + result.count + ' 只小鼠登记“' + result.kind + '”'
    } else {
      const target = statusTarget.value
      const { kind: recordedKind, ...updated } = await withBreedingReview(breeding_review => qiwulabApi.mouseStatus(target.id,
        { ...data, expected_status: target.status, expected_updated_at: target.updated_at, breeding_review }))
      rememberCustomStatus(recordedKind || kind)
      message = '已为 ' + target.mouse_code + ' 登记“' + (recordedKind || kind) + '”'
      const row = rows.value.find(r => r.id === updated.id)
      if (row) Object.assign(row, updated)
      if (active.value?.id === updated.id) {
        Object.assign(active.value, updated)
        detailOpen.value = false
      }
    }
    statusOpen.value = false
    archiveVersion.value++
    notifyBreedingUpdated()
    window.dispatchEvent(new Event('work-plan-updated'))
    ElMessage.success(message)
  } catch (e) {
    if (!['cancel', 'close'].includes(e)) ElMessage.error(apiErrorMessage(e, '保存状态失败'))
  } finally { saving.value = false }
}

watch(() => route.query.cage_id, v => {
  filters.cage_id = v ? Number(v) : null
  if (v) { filters.scope = 'all'; filters.strain = ''; columnFilters.value = {}; showStrainGate.value = false }
  if (!showStrainGate.value) search()
})
function refreshWorkResults() {
  reloadHousing()
  if (!showStrainGate.value) {
    loadLitters()
    load()
    if (activeSheet.value === 'litters') loadLitterParents()
  }
}
onMounted(async () => {
  window.addEventListener('keydown', exitExpanded)
  window.addEventListener('click', closeRowMenu)
  window.addEventListener('scroll', onWindowScroll, true)
  window.addEventListener('work-plan-updated', refreshWorkResults)
  if (route.query.cage_id) { filters.cage_id = Number(route.query.cage_id); filters.scope = 'all'; showStrainGate.value = false }
  if (route.query.strain) { filters.strain = String(route.query.strain); showStrainGate.value = false }
  if (route.query.owner_name) { filters.keyword = String(route.query.owner_name); showStrainGate.value = false }
  const reviewId = Number(route.query.review_entry)
  if (auth.isAdmin && Number.isSafeInteger(reviewId) && reviewId > 0) {
    openVoidEntry({ id: reviewId })
    const query = { ...route.query }
    delete query.review_entry
    router.replace({ query })
  }
  reloadHousing()
  if (!showStrainGate.value) {
    load()
    if (route.query.sheet === 'litters') switchSheet('litters')
    else loadLitters()
  }
  try { Object.assign(options, await qiwulabApi.options()) }
  catch { ElMessage.error('筛选选项加载失败') }
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', exitExpanded)
  window.removeEventListener('click', closeRowMenu)
  window.removeEventListener('scroll', onWindowScroll, true)
  window.removeEventListener('work-plan-updated', refreshWorkResults)
})
</script>

<style scoped>
.lab-mice-page { min-width: 0; padding-bottom: 56px; }

/* ---- Admin Strain-First Directory Stage (gemini-frontend-design) ---- */
.strain-directory { padding: 4px 2px 24px; }
.sd-header {
  display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap;
  padding-bottom: 18px; margin-bottom: 20px; border-bottom: 1px solid #e2e8f0;
}
.sd-title-block h1 {
  margin: 0; font-size: 24px; font-weight: 700; letter-spacing: -0.02em; color: #0f172a; line-height: 1.25;
}
.sd-subtitle {
  margin: 6px 0 0; font-size: 13.5px; color: #475569; font-variant-numeric: tabular-nums;
}
.sd-subtitle strong { color: #0f172a; font-weight: 700; }
.sd-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.sd-all-btn {
  height: 32px; padding: 0 14px; border-radius: 8px; border: 1px solid #cbd5e1;
  background: #ffffff; color: #1e293b; font: inherit; font-size: 13px; font-weight: 600; cursor: pointer;
  transition: background-color .16s cubic-bezier(0.22, 1, 0.36, 1), border-color .16s cubic-bezier(0.22, 1, 0.36, 1), color .16s cubic-bezier(0.22, 1, 0.36, 1);
}
.sd-all-btn:hover { background: #eff6ff; border-color: #2563eb; color: #1d4ed8; }
.sd-grid {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(224px, 1fr)); gap: 14px;
}
.sd-card {
  display: flex; flex-direction: column; gap: 8px; padding: 16px 18px; text-align: left;
  background: #ffffff; border: 1px solid #e2e8f0; border-left: 3px solid #cbd5e1; border-radius: 10px;
  cursor: pointer; font: inherit;
  transition: transform .18s cubic-bezier(0.22, 1, 0.36, 1), border-color .18s cubic-bezier(0.22, 1, 0.36, 1), box-shadow .18s cubic-bezier(0.22, 1, 0.36, 1);
}
.sd-card:hover {
  transform: translateY(-2px); border-color: #93c5fd; border-left-color: #2563eb;
  box-shadow: 0 10px 24px rgba(15, 23, 42, 0.08);
}
.sd-card-top { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
.sd-strain-name { font-size: 16px; font-weight: 700; color: #0f172a; letter-spacing: -0.01em; }
.sd-mouse-num { font-size: 21px; font-weight: 700; color: #1d4ed8; font-variant-numeric: tabular-nums; line-height: 1; }
.sd-mouse-num small { font-size: 12px; font-weight: 600; color: #64748b; }
.sd-card-meta { font-size: 13px; color: #475569; font-variant-numeric: tabular-nums; }
.sd-card-managers {
  font-size: 12.5px; color: #64748b; padding-top: 8px; border-top: 1px solid #f1f5f9;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

/* ---- Zone 1: Dedicated Horizontal Strain Switcher Ribbon ---- */
.strain-ribbon {
  display: flex; align-items: center; gap: 12px; padding: 10px 14px; margin-bottom: 10px;
  background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px;
}
.strain-ribbon-left { flex-shrink: 0; padding-right: 12px; border-right: 1px solid #e2e8f0; }
.strain-home-btn {
  display: inline-flex; align-items: center; gap: 4px; height: 28px; padding: 0 11px;
  border-radius: 7px; border: 1px solid #cbd5e1; background: #f8fafc; color: #1e293b;
  font: inherit; font-size: 12.5px; font-weight: 600; cursor: pointer; white-space: nowrap;
  transition: background-color .16s cubic-bezier(0.22, 1, 0.36, 1), border-color .16s cubic-bezier(0.22, 1, 0.36, 1), color .16s cubic-bezier(0.22, 1, 0.36, 1);
}
.strain-home-btn:hover { background: #eff6ff; border-color: #2563eb; color: #1d4ed8; }
.strain-strip { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; min-width: 0; flex: 1; }
.strain-seg {
  display: inline-flex; align-items: center; gap: 6px; height: 29px; padding: 0 11px;
  border-radius: 7px; border: 1px solid #e2e8f0; background: #f8fafc; color: #334155;
  font: inherit; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap;
  transition: background-color .15s cubic-bezier(0.22, 1, 0.36, 1), border-color .15s cubic-bezier(0.22, 1, 0.36, 1), color .15s cubic-bezier(0.22, 1, 0.36, 1);
}
.strain-seg:hover { background: #eff6ff; border-color: #93c5fd; color: #1d4ed8; }
.strain-seg.active { background: #1d4ed8; border-color: #1d4ed8; color: #ffffff; }
.strain-seg-count {
  font-size: 11.5px; font-weight: 700; font-variant-numeric: tabular-nums;
  padding: 0 5px; border-radius: 999px; background: rgba(15, 23, 42, 0.08); color: inherit;
}
.strain-seg.active .strain-seg-count { background: rgba(255, 255, 255, 0.22); color: #ffffff; }

/* ---- Zone 2: Clean Query & Lifecycle Filter Strip ---- */
.filter-panel { padding: 10px 14px; margin-bottom: 10px; }
.query-strip { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.lifecycle-seg { flex-shrink: 0; }
.query-inputs { display: flex; align-items: center; gap: 8px; flex: 1; min-width: 260px; flex-wrap: wrap; }
.cage-filter-select { width: 220px; }
.keyword-search-input { flex: 1; min-width: 180px; max-width: 300px; }
.query-right { display: flex; align-items: center; gap: 6px; margin-left: auto; flex-shrink: 0; }
.advanced-panel { margin-top: 10px; padding-top: 10px; border-top: 1px dashed #e2e8f0; display: flex; flex-direction: column; gap: 8px; }
.advanced-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.age-range { display: inline-flex; align-items: center; gap: 4px; }
.filter-meta-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 8px; padding-top: 7px; border-top: 1px solid #f1f5f9; font-size: 12.5px; color: #475569; }
.total-badge b { color: #0f172a; font-size: 13px; font-variant-numeric: tabular-nums; }
.filter-summary-text { color: #64748b; }

/* Cage option & cell type badge (Req #3) */
.cage-opt-row { display: flex; align-items: center; gap: 6px; width: 100%; }
.cage-opt-code { font-weight: 700; color: #0f172a; }
.cage-opt-sub { margin-left: auto; font-size: 11px; color: #64748b; }
.cage-cell { display: inline-flex; align-items: center; gap: 5px; flex-wrap: nowrap; }
.cage-mini-tag { display: inline-flex; align-items: center; padding: 0 6px; height: 19px; border-radius: 999px; border: 1px solid; font-size: 11px; font-weight: 600; line-height: 1; white-space: nowrap; }

/* Prominent Horizontal 2-Sheet Bar + Table-Adjacent Tools */
.sheet-bar-shell {
  display: flex; align-items: flex-end; justify-content: space-between; gap: 10px;
  flex-wrap: wrap; padding: 0 2px; margin-bottom: -1px; position: relative; z-index: 2;
}
.sheet-tabs { display: inline-flex; flex-direction: row; align-items: flex-end; gap: 6px; flex-wrap: nowrap; flex-shrink: 0; }
.sheet-tab {
  display: inline-flex; align-items: center; gap: 6px; padding: 8px 14px; white-space: nowrap; flex-shrink: 0;
  border: 1px solid #cbd5e1; border-bottom: 1px solid #cbd5e1; border-radius: 10px 10px 0 0;
  background: #f1f5f9; color: #475569; font: inherit; font-size: 13px; font-weight: 600;
  cursor: pointer; transition: background-color .16s cubic-bezier(0.22, 1, 0.36, 1), color .16s cubic-bezier(0.22, 1, 0.36, 1);
}
.sheet-tab:hover { background: #e2e8f0; color: #0f172a; }
.sheet-tab.active {
  background: #ffffff; color: #1d4ed8; border-color: #cbd5e1; border-bottom-color: #ffffff;
  box-shadow: inset 0 3px 0 #2563eb;
}
.sheet-tab-litter.active { color: #9d174d; box-shadow: inset 0 3px 0 #db2777; }
.sheet-tab-icon { font-size: 13.5px; line-height: 1; }
.sheet-pill {
  padding: 1px 7px; border-radius: 999px; font-size: 11.5px; font-weight: 700;
  background: #e2e8f0; color: #334155; font-variant-numeric: tabular-nums;
}
.sheet-tab.active .sheet-pill { background: #dbeafe; color: #1d4ed8; }
.sheet-tab-litter.active .sheet-pill { background: #fce7f3; color: #9d174d; }
.sheet-pill-warn {
  padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 700;
  background: #fef3c7; color: #b45309; border: 1px solid #f59e0b;
}
.sheet-bar-actions { display: inline-flex; align-items: center; gap: 7px; padding-bottom: 6px; flex-wrap: wrap; }
.sheet-bar-actions .el-button + .el-button { margin-left: 0; }
.tool-btn-prominent {
  display: inline-flex; align-items: center; gap: 5px; height: 28px; padding: 0 11px;
  border-radius: 7px; border: 1.5px solid #94a3b8; background: #ffffff; color: #0f172a;
  font: inherit; font-size: 12.5px; font-weight: 600; cursor: pointer; white-space: nowrap;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
  transition: background-color .16s cubic-bezier(0.22, 1, 0.36, 1), border-color .16s cubic-bezier(0.22, 1, 0.36, 1), color .16s cubic-bezier(0.22, 1, 0.36, 1);
}
.tool-btn-prominent:hover { background: #eff6ff; border-color: #2563eb; color: #1d4ed8; }
.tool-btn-prominent.active { background: #1d4ed8; border-color: #1d4ed8; color: #ffffff; }
.sheet-body-panel { border-top-left-radius: 0 !important; }

/* Collapsible / Pin-Open Action Column Header & Compact Trigger */
.action-col-header { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.action-pin-btn {
  display: inline-flex; align-items: center; justify-content: center; width: 100%;
  height: 24px; padding: 0 6px; border-radius: 6px; border: 1.5px solid #2563eb;
  background: #eff6ff; color: #1d4ed8; font: inherit; font-size: 11.5px; font-weight: 700;
  cursor: pointer; white-space: nowrap;
  transition: background-color .15s cubic-bezier(0.22, 1, 0.36, 1), color .15s cubic-bezier(0.22, 1, 0.36, 1);
}
.action-pin-btn:hover { background: #2563eb; color: #ffffff; }
.action-collapse-btn {
  height: 22px; padding: 0 7px; border-radius: 5px; border: 1px solid #93c5fd;
  background: #eff6ff; color: #1d4ed8; font: inherit; font-size: 11px; font-weight: 600; cursor: pointer; white-space: nowrap;
}
.action-collapse-btn:hover { background: #2563eb; color: #ffffff; border-color: #2563eb; }
.row-actions-compact { display: flex; justify-content: center; }
.compact-act-trigger {
  height: 22px; padding: 0 9px; border-radius: 5px; border: 1px solid #bfdbfe;
  background: #f8fafc; color: #1d4ed8; font: inherit; font-size: 12px; font-weight: 600; cursor: pointer; white-space: nowrap;
}
.compact-act-trigger:hover { background: #eff6ff; border-color: #2563eb; }
.srm-section-label { font-size: 11px; font-weight: 700; color: #64748b; padding: 3px 10px 2px; }
@media (prefers-reduced-motion: reduce) {
  .sd-card, .sd-all-btn, .strain-home-btn, .strain-seg, .sheet-tab, .tool-btn-prominent, .action-pin-btn { transition: none; }
}

/* Keep the action controls mounted. The grid does not subscribe to the pin state. */
.table-panel { padding: 0; overflow-x: auto; }
.table-panel.actions-pinned :deep(.mouse-grid-block) { width:calc(var(--data-width) + 246px); }
.table-panel.actions-pinned :deep(.action-col) { width:246px; }
.table-panel:not(.actions-pinned) :is(.action-col-header,.row-actions),
.table-panel.actions-pinned :is(.action-pin-btn,.row-actions-compact) { display:none; }
@media (prefers-reduced-motion: no-preference) {
  .actions-pinned .action-col-header, .table-panel:not(.actions-pinned) .action-pin-btn,
  .advanced-panel { animation: panel-show 150ms ease-out; }
}
@keyframes panel-show { from { opacity: .35; transform:translateY(-3px); } }
.litter-sheet-panel { padding: 16px; }
.litter-sheet-section h3 { margin: 0; font-size: 15px; color: #0f172a; }
.litter-sheet-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.litter-chips-wrap { display: flex; flex-wrap: wrap; gap: 6px; }
.litter-badge-chip {
  display: inline-flex; align-items: center; gap: 5px; padding: 2px 8px; border-radius: 6px;
  background: #fdf2f8; border: 1px solid #fbcfe8; color: #9d174d; font-size: 12px;
}
.litter-badge-chip.resolved { background: #f0fdf4; border-color: #bbf7d0; color: #166534; }
.litter-badge-chip.historical { background: #f8fafc; border-color: #cbd5e1; color: #475569; }
.litter-badge-chip small { opacity: .85; font-weight: 600; }
.pagination { padding: 12px 14px; flex-wrap: wrap; }
.mouse-code-btn { font-weight: 700; }

/* Floating Bottom Batch Bar */
.floating-batch-bar {
  position: fixed; left: 50%; bottom: 18px; transform: translateX(-50%); z-index: 1500;
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap; width: max-content; max-width: min(1120px, 94vw);
  max-height: 42vh; overflow: auto; box-sizing: border-box;
  padding: 10px 16px; border-radius: 14px; background: #0f172a; color: #f8fafc;
  box-shadow: 0 12px 32px rgba(15, 23, 42, .32), 0 0 0 1px rgba(255, 255, 255, .1);
}
.batch-count { display: flex; align-items: baseline; gap: 6px; font-size: 13px; white-space: nowrap; }
.batch-count b { font-size: 15px; color: #60a5fa; }
.batch-count small { color: #94a3b8; font-size: 12px; }
.batch-divider { width: 1px; height: 22px; background: #334155; }
.batch-group { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.batch-group .el-button + .el-button { margin-left: 0; }
.gel-pin { border:1px solid #566883; background:transparent; color:#dbeafe; padding:4px 8px; border-radius:5px; font-size:12px; cursor:pointer }
.gel-pin[aria-pressed=true] { color:#99f6e4; border-color:#14b8a6 }
.batch-group-label { font-size: 11px; color: #94a3b8; font-weight: 600; margin-right: 2px; }
.status-recipients { display: flex; flex-wrap: wrap; gap: 6px; max-height: 110px; overflow: auto; margin-bottom: 14px; }
.status-recipients span { background: #f0f4fb; color: #344760; border-radius: 5px; padding: 4px 8px; font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
.status-shortcuts { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px; margin-bottom: 16px; }
.status-entry { display:flex; align-items:center; width:100%; gap:8px; }
.status-entry > .el-input { flex:1; min-width:0; }
.status-length { margin-left:5px; font-size:12px; font-variant-numeric:tabular-nums; color:var(--el-text-color-secondary); }
.recent-status-name { max-width:min(240px, 65vw); white-space:normal; overflow-wrap:anywhere; line-height:20px; }
.status-shortcuts button { border: 1px solid #dce3ee; padding: 8px 0; border-radius: 6px; background: white; color: var(--kind-color); cursor: pointer; font-weight: 600; }
.status-shortcuts button:hover { border-color: var(--kind-color); }
.status-shortcuts button[aria-pressed=true] { background: var(--kind-color); border-color: var(--kind-color); color: white; }
.batch-clear-btn { color: #cbd5e1 !important; margin-left: 2px; }
.batch-slide-enter-active, .batch-slide-leave-active { transition: opacity .16s ease, transform .16s ease; }
.batch-slide-enter-from, .batch-slide-leave-to { opacity: 0; transform: translate(-50%, 16px); }

/* Detail Drawer */
.drawer-top-summary { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 10px 12px; margin-bottom: 12px; }
.drawer-badges { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.drawer-quick-ops { display: flex; gap: 6px; }
.edit-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0 14px; }
.cage-reason-box { background: #eff6ff; border: 1px solid #bfdbfe; border-left: 4px solid #2563eb; border-radius: 8px; padding: 10px 12px; margin-bottom: 14px; }
.reason-presets { display: flex; gap: 6px; flex-wrap: wrap; }
.preset-chip { font-size: 11.5px; padding: 2px 9px; border-radius: 999px; border: 1px solid #cbd5e1; background: #fff; color: #334155; cursor: pointer; }
.preset-chip:hover { border-color: #2563eb; color: #1d4ed8; background: #eff6ff; }
.drawer-save-bar { position: sticky; bottom: 0; background: #fff; padding: 10px 0 4px; border-top: 1px solid #e2e8f0; display: flex; gap: 8px; z-index: 5; }
.card-head-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.danger-zone { margin-top: 18px; padding: 12px 14px; border: 1px solid #fecaca; background: #fef2f2; border-radius: 10px; display: flex; justify-content: space-between; align-items: center; gap: 12px; }

/* Move Dialog */
.move-summary-box { display: flex; flex-wrap: wrap; gap: 6px; max-height: 120px; overflow: auto; padding: 8px 10px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; margin-bottom: 14px; }
.move-mouse-chip { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 6px; background: #fff; border: 1px solid #cbd5e1; font-size: 12px; }
.move-mouse-chip small { color: #64748b; }

.void-checks { margin: 12px 0; padding: 10px 12px; border-radius: 6px; background: #fff7ed; color: #78350f; }
.void-checks ul { margin: 6px 0 0; padding-left: 20px; }
.litter-summary { color: #9d174d; font-weight: 600; }
.expanded-list { position: fixed; inset: 0; z-index: 1800; padding: 12px; background: #f1f5f9; overflow: auto; box-sizing: border-box; }
.detail-card { border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px; margin-bottom: 14px; background: #fff; }
.detail-card h3 { margin: 0 0 10px; font-size: 15px; }
.genes-card { border-top: 3px solid #8b5cf6; }
.treatment-card { border-top: 3px solid #f59e0b; background: #fffdf6; }
.notes-card { border-top: 3px solid #16a34a; background: #f7fff9; }
.gene-table-scroll { overflow: auto; }
.gene-summary { border-collapse: collapse; width: 100%; text-align: center; }
.gene-summary th, .gene-summary td { border: 1px solid #ddd6fe; padding: 8px; }
.gene-summary th { background: #f5f3ff; }
.shared-palette { display: flex; gap: 6px; flex-wrap: wrap; width: 100%; margin-top: 8px; }
.shared-palette button { width: 24px; height: 24px; border-radius: 4px; border: 1px solid #94a3b8; cursor: pointer; }
.ear-control { display:flex; align-items:center; min-width:0; width:100%; gap:8px; }
.ear-control :deep(.el-input) { min-width:0; flex:1; }
.former-ear { display:block; min-width:0; max-width:100%; color:#546980; font-size:11px; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; }
.pending-ear { border-radius:4px; background:#fff2d8; color:#995d05; font-size:11px; padding:2px 5px; }
.mouse-code-cell { display: flex; flex-wrap: wrap; align-items: center; gap: 3px 4px; line-height: 1.3; }
.mark-chip { display: inline-block; padding: 0 6px; border-radius: 4px; font-size: 11px; line-height: 16px; color: #fff; background: var(--c); white-space: nowrap; }
.gene-block { display: inline-block; min-width: 34px; padding: 0 6px; border-radius: 4px; font-weight: 600; line-height: 20px; }
.gene-legend { margin-left: auto; display: inline-flex; gap: 4px; flex-wrap: wrap; align-items: center; }
.gene-chip { font-size: 11px; padding: 0 6px; border-radius: 4px; line-height: 18px; }
.batch-review-targets { max-height: 180px; overflow: auto; margin-bottom: 16px; padding: 8px 12px; background: #f1f5f9; border-radius: 6px; overflow-wrap: anywhere; }
.batch-review-targets p { margin: 4px 0 8px; }
.parent-event { display: block; color: #9f1239; font-size: 12px; overflow-wrap: anywhere; }
.new-cage { display: flex; flex-wrap: wrap; gap: 6px; }
.mb8 { margin-bottom: 8px; }
.column-choices { display: flex; flex-direction: column; max-height: 380px; overflow: auto; }
.history-entry { font-size: 13px; padding: 10px 0; line-height: 1.65; border-bottom: 1px solid #eee; }
.row-actions { display: flex; align-items: center; flex-wrap: nowrap; white-space: nowrap; }
.row-actions > * { display: inline-flex; align-items: center; height: 22px; margin: 0 !important; padding: 0 7px !important; }
.row-actions > * + * { border-left: 1px solid #e2e8f0; }
.row-actions > *:first-child { padding-left: 0 !important; }
.cell-ellipsis { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cell-link {
  border: 0; background: transparent; padding: 0; color: #2563eb; cursor: pointer;
  font: inherit; line-height: 1.4;
}
.cell-link:hover { color: #1d4ed8; text-decoration: underline; }
.row-act-btn {
  border: 0; background: transparent; color: #475569; cursor: pointer;
  font: inherit; font-size: 12px; white-space: nowrap;
}
.row-act-btn:hover { color: #0f172a; }
.row-act-btn.primary { color: #2563eb; font-weight: 500; }
.row-act-btn.primary:hover { color: #1d4ed8; }
.tail-badge {
  display: inline-block; padding: 0 6px; border-radius: 4px; font-size: 11px; line-height: 18px;
  color: #b45309; background: #fffbeb; border: 1px solid #fcd34d; white-space: nowrap;
}
.shared-row-menu {
  position: fixed; z-index: 3000; min-width: 148px; max-height: 320px; overflow-y: auto;
  background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 4px;
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.16);
}
.srm-item {
  display: flex; align-items: center; width: 100%; border: 0; background: transparent;
  padding: 6px 10px; border-radius: 5px; color: #334155; font: inherit; font-size: 12.5px;
  text-align: left; cursor: pointer; white-space: nowrap;
}
.srm-item:hover { background: #eff6ff; color: #1d4ed8; }
.srm-item.primary { color: #2563eb; font-weight: 600; }
.srm-item.danger { color: #dc2626; }
.srm-item.danger:hover { background: #fef2f2; color: #b91c1c; }
.srm-divider { height: 1px; background: #e2e8f0; margin: 4px 0; }
.status-cell { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
.status-cell .status-tag { max-width: 100%; box-sizing: border-box; white-space: normal; overflow-wrap: anywhere; line-height: 18px; }
.status-tag { display: inline-block; padding: 0 8px; border-radius: 6px; border: 1px solid #cbd5e1; font-size: 12px; font-weight: 600; line-height: 20px; background: #f8fafc; color: #475569; white-space: nowrap; }
.status-tag.clickable { cursor: pointer; font-family: inherit; }
.status-tag.clickable:hover { filter: brightness(.95); }
.status-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; vertical-align: middle; }
.latest-note { display: inline-flex; align-items: center; gap: 5px; max-width: 340px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.latest-note small { color: #94a3b8; font-variant-numeric: tabular-nums; flex-shrink: 0; }
.note-dot { flex: 0 0 7px; height: 7px; border-radius: 50%; background: var(--c); }
@media (max-width: 640px) {
  .edit-grid-2 { grid-template-columns: 1fr; }
  .floating-batch-bar { padding: 8px 12px; gap: 6px; }
}
</style>
