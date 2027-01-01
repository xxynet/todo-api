<script setup lang="ts">
import { ArrowDown, ArrowUp, Picture } from '@element-plus/icons-vue'
import { computed, ref, watch } from 'vue'
import type { TodoItem } from '../api/types'
import { t } from '../i18n'
import TodoImage from './TodoImage.vue'
import { markdown } from './markdown'

const props = defineProps<{ item: TodoItem }>()
const expanded = ref(false)
const excerpt = ref<HTMLElement | null>(null)
const clipped = ref(false)

// The collapsed preview is raw text. Keep formatted content accessible even when it fits.
const hasFormatting = computed(() =>
  markdown.parse(props.item.description ?? '', {}).some(token =>
    !['paragraph_open', 'paragraph_close', 'inline'].includes(token.type) ||
    token.children?.some(child => child.type !== 'text' && child.type !== 'softbreak'),
  ),
)

watch([excerpt, () => props.item.description], ([element], _, onCleanup) => {
  if (!element) return
  const measure = () => {
    clipped.value = element.scrollHeight > element.clientHeight
  }
  measure()
  const observer = new ResizeObserver(measure)
  observer.observe(element)
  onCleanup(() => observer.disconnect())
}, { flush: 'post' })
</script>

<template>
  <div v-if="item.description || item.image_ids.length" class="todo-description">
    <div v-if="!expanded && item.description" ref="excerpt" class="excerpt">{{ item.description }}</div>
    <template v-if="expanded">
      <div v-if="item.description" class="markdown" v-html="markdown.render(item.description)" />
      <div v-if="item.image_ids.length" class="todo-attachments">
        <div v-for="id in item.image_ids" :key="id" class="todo-thumbnail">
          <TodoImage :todo-id="item.id" :image="id" />
        </div>
      </div>
    </template>
    <button v-if="expanded || item.image_ids.length || clipped || hasFormatting" class="btn btn-sm btn-soft toggle" type="button" :aria-expanded="expanded" @click.stop="expanded = !expanded">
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
.todo-attachments { margin-block: 8px; }
.toggle { margin-top: 6px; }
.count { display: inline-flex; align-items: center; gap: 4px; border-left: 1px solid var(--primary-border); padding-left: 8px; }
</style>
