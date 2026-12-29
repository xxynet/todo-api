<script setup lang="ts">
import { computed, nextTick, reactive, ref, useId, watch } from 'vue'
import type { Category, Todo, TodoItem, TodoUpdatePayload } from '../api/types'
import DateTimePicker from './DateTimePicker.vue'
import { ApiError, getErrorMessage } from '../api/client'
import { createTodo, updateTodo } from '../api/todos'
import { useSession } from '../stores/session'
import { toast } from '../composables/toast'
import {
  formatDateTimeLocal,
  parseApiDate,
  sameInstant,
  toIsoDateTime,
} from '../utils/datetime'
import { t } from '../i18n'
import AppModal from './AppModal.vue'
import { Close, Picture } from '@element-plus/icons-vue'
import TodoImage from './TodoImage.vue'
import TagInput from './TagInput.vue'
import AppSelect, { type AppSelectOption } from './AppSelect.vue'

const props = defineProps<{
  open: boolean
  initialStart?: string
  todo: TodoItem | null
  categories: Category[]
}>()

const emit = defineEmits<{ close: []; saved: [todo: Todo] }>()

const formId = useId()
const formElement = ref<HTMLFormElement>()
const session = useSession()
const isEdit = computed(() => props.todo !== null)
const isSubtask = computed(() => props.todo?.parent_id != null)

const categoryOptions = computed<AppSelectOption<string>[]>(() => [
  { value: 'none', label: t('todoForm.uncategorized') },
  ...props.categories.map((category) => ({ value: String(category.id), label: category.name })),
])

const form = reactive({
  title: '',
  description: '',
  categoryId: 'none',
  tags: [] as string[],
  startAt: '',
  endAt: '',
})

const modes = ['none', 'point', 'range'] as const
const mode = ref<(typeof modes)[number]>('none')
const startLabel = computed(() => mode.value === 'point' ? t('todoForm.point') : t('todoForm.startLabel'))

function localTime(value?: string | null) {
  const date = parseApiDate(value)
  return date ? formatDateTimeLocal(date) : ''
}

// Keep seconds and the original UTC offset when the picker minute hasn't changed.
function pickerTime(value: string, original?: string | null) {
  return original && value === localTime(original) ? original : toIsoDateTime(value)
}

const schedule = computed(() => ({
  scheduled_start_at: mode.value === 'none' ? null : pickerTime(form.startAt, props.todo?.scheduled_start_at),
  scheduled_end_at: mode.value === 'range' ? pickerTime(form.endAt, props.todo?.scheduled_end_at) : null,
}))

const errors = reactive({ title: '', schedule: '' })
watch([mode, schedule], () => { errors.schedule = '' })
const formError = ref('')
watch(formError, (message) => {
  if (message) formElement.value?.querySelector('.form-banner')?.scrollIntoView({ block: 'nearest' })
}, { flush: 'post' })
const submitting = ref(false)
const images = ref<(number | string)[]>([])
const reading = ref(false)
const imagePicker = ref<HTMLInputElement>()
const uploadDisabled = computed(() => reading.value || submitting.value || images.value.length >= 4)

async function addImages(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  formError.value = ''
  if (images.value.length + files.length > 4 || files.some(file =>
    !['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 2 * 1024 * 1024
  )) {
    formError.value = t('todo.images')
    return
  }
  const draft = images.value
  reading.value = true
  try {
    const urls = await Promise.all(files.map(file => new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = () => reject(reader.error)
      reader.readAsDataURL(file)
    })))
    if (draft === images.value) draft.push(...urls)
  } catch (error) {
    if (draft === images.value) formError.value = getErrorMessage(error)
  } finally {
    if (draft === images.value) reading.value = false
  }
}

watch(
  () => props.open,
  (open) => {
    // A new array invalidates pending FileReader callbacks from the previous form.
    images.value = open ? [...(props.todo?.image_ids ?? [])] : []
    reading.value = false
    if (open) resetForm()
  },
)

function resetForm(): void {
  const todo = props.todo
  form.title = todo?.title ?? ''
  form.description = todo?.description ?? ''
  form.categoryId = todo?.category_id != null ? String(todo.category_id) : 'none'
  form.tags = todo ? [...todo.tags] : []
  form.startAt = todo ? localTime(todo.scheduled_start_at) : props.initialStart ?? ''
  form.endAt = localTime(todo?.scheduled_end_at)
  mode.value = form.endAt ? 'range' : form.startAt ? 'point' : 'none'
  errors.title = ''
  errors.schedule = ''
  formError.value = ''
  submitting.value = false
}

function validate(): boolean {
  errors.title = ''
  errors.schedule = ''
  const title = form.title.trim()
  if (!title) {
    errors.title = t('todoForm.error.titleRequired')
  } else if (title.length > 200) {
    errors.title = t('todoForm.error.titleLong')
  }
  const start = parseApiDate(schedule.value.scheduled_start_at)
  const end = parseApiDate(schedule.value.scheduled_end_at)
  if (mode.value === 'point' && !start) {
    errors.schedule = t('todoForm.error.pointRequired')
  } else if (mode.value === 'range') {
    if (!start || !end) errors.schedule = t('todoForm.error.rangeRequired')
    else if (end < start) errors.schedule = t('todoForm.error.endBeforeStart')
  }
  return !errors.title && !errors.schedule
}

function sameTags(a: string[], b: string[]): boolean {
  const normalize = (list: string[]) => list.map((tag) => tag.trim().toLowerCase()).sort()
  return JSON.stringify(normalize(a)) === JSON.stringify(normalize(b))
}

async function submit(): Promise<void> {
  if (reading.value || submitting.value) return
  if (!validate()) {
    await nextTick()
    const error = formElement.value?.querySelector('.field-error')
    const target = error?.closest('.field') ?? error
    target?.scrollIntoView({ block: 'nearest' })
    return
  }
  submitting.value = true
  formError.value = ''
  try {
    const saved = isEdit.value ? await patchExisting() : await createNew()
    if (saved !== null) {
      toast.success(isEdit.value ? t('todoForm.updated') : t('todoForm.created'))
      emit('saved', saved)
    } else {
      toast.info(t('todoForm.noChanges'))
      emit('close')
    }
  } catch (error) {
    formError.value = getErrorMessage(error)
  } finally {
    submitting.value = false
  }
}

async function createNew(): Promise<Todo> {
  const me = session.user.value
  if (!me) throw new ApiError(0, t('errors.sessionExpired'))
  return createTodo({
    user_id: me.id,
    images: images.value.filter((image): image is string => typeof image === 'string'),
    title: form.title.trim(),
    description: form.description.trim() || null,
    category_id: form.categoryId === 'none' ? null : Number(form.categoryId),
    tags: [...form.tags],
    ...schedule.value,
  })
}

async function patchExisting(): Promise<Todo | null> {
  const original = props.todo!
  const changes: TodoUpdatePayload = {}
  if (images.value.length !== original.image_ids.length ||
      images.value.some((image, i) => image !== original.image_ids[i])) {
    changes.images = images.value
  }

  const title = form.title.trim()
  if (title !== original.title) changes.title = title

  const description = form.description.trim() || null
  if (description !== original.description) changes.description = description

  const categoryId = form.categoryId === 'none' ? null : Number(form.categoryId)
  if (!isSubtask.value && categoryId !== original.category_id) changes.category_id = categoryId

  if (!sameTags(form.tags, original.tags)) changes.tags = [...form.tags]

  for (const key of ['scheduled_start_at', 'scheduled_end_at'] as const) {
    if (!sameInstant(schedule.value[key], original[key])) changes[key] = schedule.value[key]
  }

  if (Object.keys(changes).length === 0) return null
  return updateTodo(original.id, changes)
}
</script>

<template>
  <AppModal :open="open" :title="isSubtask ? t('subtasks.edit') : isEdit ? t('todoForm.editTitle') : t('todoForm.createTitle')" width="600px" @close="!submitting && emit('close')">
    <form :id="formId" ref="formElement" class="form" novalidate @submit.prevent="submit">
      <div v-if="formError" class="form-banner banner-error">{{ formError }}</div>

      <div class="field">
        <label for="todo-title">{{ t('todoForm.titleLabel') }} <span class="required">*</span></label>
        <input
          id="todo-title"
          v-model="form.title"
          type="text"
          maxlength="200"
          :placeholder="t('todoForm.titlePlaceholder')"
          :class="{ invalid: errors.title }"
        />
        <p v-if="errors.title" class="field-error">{{ errors.title }}</p>
      </div>

      <div class="field">
        <label for="todo-description">{{ t('todoForm.descriptionLabel') }}</label>
        <textarea
          id="todo-description"
          v-model="form.description"
          rows="3"
          :placeholder="t('todoForm.descriptionPlaceholder')"
        ></textarea>
      </div>

      <div class="field">
        <input ref="imagePicker" hidden type="file" accept="image/jpeg,image/png,image/webp" multiple
          :disabled="uploadDisabled" @change="addImages" />
        <div class="image-picker">
          <button class="btn btn-soft" type="button" :disabled="uploadDisabled"
            aria-describedby="image-limits" @click="imagePicker?.click()">
            <Picture class="icon" aria-hidden="true" />
            {{ t('todo.addImages') }}
            <span>{{ images.length }}/4</span>
          </button>
          <span id="image-limits">{{ t('todo.images') }}</span>
        </div>
        <div v-if="images.length" class="attachments">
          <div v-for="(image, index) in images" :key="index" class="thumbnail">
            <TodoImage :todo-id="todo?.id" :image="image" />
            <button
              class="remove-image"
              type="button"
              :aria-label="t('todo.removeImage')"
              :disabled="submitting"
              @click="images.splice(index, 1)"
            >
              <Close class="icon" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>

      <div v-if="!isSubtask" class="field">
        <label>{{ t('todoForm.categoryLabel') }}</label>
        <AppSelect
          v-model="form.categoryId"
          block
          :options="categoryOptions"
          :placeholder="t('todoForm.categoryPlaceholder')"
          :aria-label="t('todoForm.categoryLabel')"
        />
      </div>

      <div class="field">
        <label>{{ t('todoForm.tagsLabel') }}</label>
        <TagInput v-model="form.tags" :placeholder="t('todoForm.tagsPlaceholder')" />
      </div>

      <div class="field">
        <label id="schedule-label">{{ t('todoForm.schedule') }}</label>
        <div class="segmented schedule-modes" role="group" aria-labelledby="schedule-label">
          <button v-for="option in modes" :key="option" type="button"
            :class="{ active: mode === option }" :aria-pressed="mode === option"
            :disabled="submitting" @click="mode = option">
            {{ t(`todoForm.${option}`) }}
          </button>
        </div>
      </div>
      <div v-if="mode !== 'none'" :class="{ 'form-row': mode === 'range' }">
        <div class="field">
          <label for="todo-start">{{ startLabel }}</label>
          <DateTimePicker id="todo-start" v-model="form.startAt" :label="startLabel" />
        </div>
        <div v-if="mode === 'range'" class="field">
          <label for="todo-end">{{ t('todoForm.endLabel') }}</label>
          <DateTimePicker id="todo-end" v-model="form.endAt" :initial="form.startAt" :label="t('todoForm.endLabel')" />
        </div>
      </div>
      <p v-if="errors.schedule" role="alert" class="field-error">{{ errors.schedule }}</p>
    </form>
    <template #footer>
      <div class="form-actions">
        <button type="button" class="btn" :disabled="submitting" @click="emit('close')">
          {{ t('common.cancel') }}
        </button>
        <button :form="formId" type="submit" class="btn btn-primary" :disabled="reading || submitting">
          <span v-if="submitting" class="spinner"></span>
          {{ submitting ? t('common.saving') : isEdit ? t('todoForm.saveChanges') : t('todoForm.createSubmit') }}
        </button>
      </div>
    </template>
  </AppModal>
</template>

<style scoped>
.schedule-modes button { flex: 1; padding: 8px 4px; }
.schedule-modes button:focus-visible { outline: 2px solid var(--primary); outline-offset: 1px; }
.schedule-modes button:disabled { opacity: .55; cursor: wait; }
.image-picker { display: flex; align-items: center; gap: 8px 12px; flex-wrap: wrap; }
#image-limits { font-size: 12px; color: var(--text-secondary); }
.attachments { display: flex; flex-wrap: wrap; gap: 10px; }
.thumbnail {
  position: relative;
  width: 112px;
  aspect-ratio: 1;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--bg);
}
.thumbnail :deep(img) {
  width: 100%;
  height: 100%;
  margin: 0;
  object-fit: contain;
}
.remove-image {
  position: absolute;
  top: 5px;
  right: 5px;
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: rgb(15 23 42 / 75%);
  color: white;
  cursor: pointer;
  transition: opacity .15s, background .15s;
}
.remove-image:hover { background: var(--danger); }
.remove-image:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
@media (hover: hover) and (pointer: fine) and (not (any-pointer: coarse)) {
  .thumbnail:not(:hover):not(:focus-within) .remove-image {
    opacity: 0;
    pointer-events: none;
  }
}
@media (any-pointer: coarse) {
  .remove-image { width: 32px; height: 32px; }
}
</style>
