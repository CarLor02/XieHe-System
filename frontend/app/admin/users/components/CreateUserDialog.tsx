import { useState, type FormEvent } from 'react';
import { validateCreateUserForm } from '@xiehe/auth-core';
import { getApiErrorMessage } from '@xiehe/api-client';
import { AppDialog } from '@/components/overlay/overlay-components';
import { Button } from '@/components/ui/SimpleButton';
import * as userManagementApi from '@/services/userManagement/userManagementApi';

const fields = [
  { name: 'username', label: '用户名', type: 'text', maxLength: 50 },
  { name: 'full_name', label: '姓名', type: 'text', maxLength: 50 },
  { name: 'email', label: '邮箱', type: 'email', maxLength: 100 },
  { name: 'phone', label: '手机号（选填）', type: 'tel', maxLength: 20 },
  { name: 'password', label: '初始密码', type: 'password', maxLength: 128 },
  {
    name: 'confirm_password',
    label: '确认密码',
    type: 'password',
    maxLength: 128,
  },
] as const;

interface Props {
  onCancel: () => void;
  onCreated: (username: string) => void;
}

export default function CreateUserDialog({ onCancel, onCreated }: Props) {
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const form = new FormData(event.currentTarget);
    const read = (name: string) => String(form.get(name) ?? '');
    const input = {
      username: read('username').trim(),
      full_name: read('full_name').trim(),
      email: read('email').trim(),
      phone: read('phone').trim(),
      password: read('password'),
      confirm_password: read('confirm_password'),
    };
    const issues = validateCreateUserForm(input);
    setErrors(issues);
    setFailure('');
    if (Object.keys(issues).length) return;

    setSaving(true);
    try {
      const user = await userManagementApi.requestCreateUser({
        ...input,
        phone: input.phone || null,
      });
      onCreated(user.username);
    } catch (error) {
      setFailure(getApiErrorMessage(error, '创建用户失败，请重试'));
      setSaving(false);
    }
  }

  return (
    <AppDialog
      open
      title="新增用户"
      closeOnEscape={!saving}
      onOpenChange={open => {
        if (!open && !saving) onCancel();
      }}
      titleClassName="not-sr-only mb-5 text-lg font-semibold"
      contentClassName="max-h-[90vh] w-[min(32rem,calc(100%-2rem))] overflow-y-auto border-gray-200 bg-white p-6 text-gray-900"
    >
      <form onSubmit={submit} noValidate>
        <div className="grid gap-4 sm:grid-cols-2">
          {fields.map(field => (
            <div key={field.name}>
              <label
                htmlFor={field.name}
                className="mb-1 block text-sm font-medium"
              >
                {field.label}
              </label>
              <input
                id={field.name}
                name={field.name}
                type={field.type}
                required={field.name !== 'phone'}
                maxLength={field.maxLength}
                autoComplete={
                  field.type === 'password' ? 'new-password' : 'off'
                }
                disabled={saving}
                aria-invalid={Boolean(errors[field.name])}
                aria-describedby={
                  errors[field.name] ? `${field.name}-error` : undefined
                }
                className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-blue-500"
              />
              {errors[field.name] && (
                <p
                  role="alert"
                  id={`${field.name}-error`}
                  className="mt-1 text-xs text-red-700"
                >
                  {errors[field.name]}
                </p>
              )}
            </div>
          ))}
        </div>
        {failure && (
          <p role="alert" className="mt-4 text-sm text-red-700">
            {failure}
          </p>
        )}
        <div className="mt-6 flex justify-end gap-2">
          <Button
            type="button"
            variant="outline"
            disabled={saving}
            onClick={onCancel}
          >
            取消
          </Button>
          <Button type="submit" loading={saving}>
            {saving ? '创建中…' : '创建用户'}
          </Button>
        </div>
      </form>
    </AppDialog>
  );
}
