<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { Download } from '@element-plus/icons-vue'
import AppModal from './AppModal.vue'
import { apiRequest, getErrorMessage } from '../api/client'
import { t } from '../i18n'

const props = defineProps<{ todoId?: number; image: number | string }>()
const src = ref('')
const error = ref('')
const loaded = ref(false)
const retry = ref(0)
const preview = ref(false)
const trigger = ref<HTMLButtonElement>()
const fullImage = ref<HTMLImageElement>()

async function showPreview() {
  preview.value = true
  await nextTick()
  fullImage.value?.focus({ preventScroll: true })
}

async function closePreview() {
  preview.value = false
  await nextTick()
  trigger.value?.focus({ preventScroll: true })
}

watch(() => [props.todoId, props.image, retry.value] as const, async ([id, image], _, cleanup) => {
  const controller = new AbortController()
  let objectUrl: string | undefined
  cleanup(() => {
    controller.abort()
    if (objectUrl) URL.revokeObjectURL(objectUrl)
  })
  preview.value = false
  loaded.value = false
  src.value = error.value = ''
  try {
    if (typeof image === 'string') {
      src.value = image
      return
    }
    const blob = await apiRequest<Blob>(`/todos/${id}/images/${image}`, {
      responseType: 'blob',
      signal: controller.signal,
    })
    if (controller.signal.aborted) return
    objectUrl = URL.createObjectURL(blob)
    src.value = objectUrl
  } catch (e) {
    if (!controller.signal.aborted) error.value = getErrorMessage(e) || t('todo.imageError')
  }
}, { immediate: true })
</script>

<template>
  <span v-if="error" class="field-error">
    {{ error }}
    <button v-if="typeof image === 'number'" type="button" class="btn btn-sm btn-soft" @click.stop="retry++">
      {{ t('todo.retryImage') }}
    </button>
  </span>
  <template v-else>
    <span v-if="!loaded" class="spinner spinner-lg" role="status" :aria-label="t('common.loading')" />
    <button v-if="src" v-show="loaded" ref="trigger" type="button" class="preview-trigger"
      :aria-label="t('todo.previewImage')" aria-haspopup="dialog" @click.stop="showPreview">
      <img :key="src" :src="src" :alt="t('history.image_ids')" @load="loaded = true" @error="error = t('todo.imageError')" />
    </button>
    <AppModal v-if="preview" open trap-focus width="960px" :title="t('todo.previewImage')" @close="closePreview">
      <template #actions>
        <a class="btn btn-sm btn-soft download" :href="src" :download="`todo-${todoId ?? 'new'}-image`">
          <Download class="icon" aria-hidden="true" />
          {{ t('todo.downloadImage') }}
        </a>
      </template>
      <img ref="fullImage" class="full-image" :src="src" :alt="t('history.image_ids')" tabindex="0" />
    </AppModal>
  </template>
</template>

<style scoped>
.preview-trigger, .field-error { position: absolute; inset: 0; }
.preview-trigger { padding: 0; border: 0; background: transparent; cursor: zoom-in; }
.preview-trigger:hover { background: var(--hover-strong); }
.preview-trigger:focus-visible, .full-image:focus-visible { outline: 2px solid var(--primary); outline-offset: -3px; }
.preview-trigger img { display: block; width: 100%; height: 100%; object-fit: contain; }
.full-image { display: block; max-width: 100%; height: auto; margin: 8px auto 0; }
.download { margin-inline: auto 8px; text-decoration: none; }
.field-error { padding: 6px; overflow: auto; white-space: normal; overflow-wrap: anywhere; }
.field-error button { white-space: normal; }
</style>
