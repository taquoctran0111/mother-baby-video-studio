import js from '@eslint/js'
import tseslint from '@vue/eslint-config-typescript'
import vue from 'eslint-plugin-vue'

export default [
  {
    ignores: ['node_modules/**', 'dist/**', '.vite/**'],
  },
  js.configs.recommended,
  ...tseslint(),
  ...vue.configs['flat/recommended'],
  {
    rules: {
      '@typescript-eslint/no-explicit-any': 'error',
    },
  },
]
