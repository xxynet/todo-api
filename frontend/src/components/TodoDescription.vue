<script setup lang="ts">
import { ArrowDown, ArrowUp, Picture } from '@element-plus/icons-vue'
import { ref } from 'vue'
import type { TodoItem } from '../api/types'
import { t } from '../i18n'
import TodoImage from './TodoImage.vue'
import { markdown } from './markdown'

defineProps<{ item: TodoItem }>()
const expanded = ref(false)
</script>

<template>
  <div v-if="item.description || item.image_ids.length" class="todo-description">
    <div v-if="!expanded && item.description" class="excerpt">{{ item.description }}</div>
    <template v-if="expanded">
      <div v-if="item.description" class="markdown" v-html="markdown.render(item.description)" />
      <TodoImage v-for="id in item.image_ids" :key="id" :todo-id="item.id" :image="id" />
    </template>
    <button class="btn btn-sm btn-soft toggle" type="button" :aria-expanded="expanded" @click.stop="expanded = !expanded">
      <component :is="expanded ? ArrowUp : ArrowDown" class="icon" aria-hidden="true" />
      {{ t(expanded ? 'todo.collapse' : 'todo.expand') }}
      <span v-if="item.image_ids.length" class="count">
        <Picture class="icon" aria-hidden="true" />
        {{ t('history.image_ids') }} ({{ item.image_ids.length }})
      </span>
    </button>
  </div>
</template>

<style scoped>
.excerpt { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.markdown { white-space: normal; overflow-x: auto; color: var(--text); }
.markdown :deep(img) { max-width: 100%; }
.markdown :deep(pre) { overflow-x: auto; padding: 10px; background: #80808016; }
.markdown :deep(ul), .markdown :deep(ol) { padding-inline-start: 1.5em; }
.markdown :deep(p) { margin-block: .5em; }
.toggle { margin-top: 6px; }
.count { display: inline-flex; align-items: center; gap: 4px; border-left: 1px solid var(--primary-border); padding-left: 8px; }
</style>
