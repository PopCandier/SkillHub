import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import Switch from './Switch.vue'

describe('Switch', () => {
  it('renders checked state and emits update on click', async () => {
    const wrapper = mount(Switch, { props: { modelValue: true } })
    const root = wrapper.find('[role="switch"]')
    expect(root.exists()).toBe(true)
    expect(root.attributes('data-state')).toBe('checked')

    await root.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([false])
  })

  it('emits true when unchecked and clicked', async () => {
    const wrapper = mount(Switch, { props: { modelValue: false } })
    await wrapper.find('[role="switch"]').trigger('click')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([true])
  })
})