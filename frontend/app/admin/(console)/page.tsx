import { redirect } from 'next/navigation';
import { adminTabs } from './tabs';

export default function AdminPage() {
  redirect(adminTabs[0].href);
}
