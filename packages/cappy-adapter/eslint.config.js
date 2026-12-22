import tseslint from 'typescript-eslint';

/** Places a written type belongs that no typescript-eslint rule checks. `for...of` bindings have no annotation position. */
const UNANNOTATED = [
  'VariableDeclaration:not(ForOfStatement > VariableDeclaration) > VariableDeclarator:not([id.typeAnnotation]):not([init.type="TSSatisfiesExpression"]):not([init.typeAnnotation.typeName.name="const"])',
  ':function > Identifier.params:not([typeAnnotation])',
  ':function > ObjectPattern.params:not([typeAnnotation])',
  ':function > AssignmentPattern.params:not([left.typeAnnotation])',
  'PropertyDefinition:not([typeAnnotation])',
];

export default tseslint.config(
  { ignores: ['dist/**'] },
  {
    files: ['src/**/*.ts'],
    extends: [tseslint.configs.recommendedTypeChecked],
    languageOptions: {
      parserOptions: { project: './tsconfig.json', tsconfigRootDir: import.meta.dirname },
    },
    linterOptions: { reportUnusedDisableDirectives: 'error' },
    rules: {
      // `let` marks intentional mutable state, even when the binding is never replaced.
      'prefer-const': 'off',
      // A literal type on the declaration is the house way to say a value is exactly that literal.
      '@typescript-eslint/prefer-as-const': 'off',
      // A leading underscore marks a parameter that exists for its type.
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      '@typescript-eslint/explicit-function-return-type': ['error', { allowExpressions: false, allowTypedFunctionExpressions: false }],
      '@typescript-eslint/no-floating-promises': ['error', { ignoreVoid: false }],
      '@typescript-eslint/no-non-null-assertion': 'error',
      '@typescript-eslint/switch-exhaustiveness-check': ['error', { considerDefaultExhaustiveForUnions: true }],
      '@typescript-eslint/consistent-type-imports': 'error',
      '@typescript-eslint/no-import-type-side-effects': 'error',
      'no-restricted-syntax': ['error', ...UNANNOTATED.map((selector) => ({ selector, message: 'Write the type.' }))],
    },
  },
);
