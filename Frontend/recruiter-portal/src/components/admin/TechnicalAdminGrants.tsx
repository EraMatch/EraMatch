import { useEffect, useState } from 'react';
import { toast } from 'sonner';
import { Card } from '../ui/card';
import { Switch } from '../ui/switch';
import { aiSettingsService, type Grant } from '../../services/aiSettings.service';

export function TechnicalAdminGrants() {
    const [grants, setGrants] = useState<Grant[]>([]);
    const [error, setError] = useState('');

    useEffect(() => {
        aiSettingsService.grants().then(setGrants).catch((e) => setError(e.message));
    }, []);

    const toggle = async (user: Grant, granted: boolean) => {
        try {
            await aiSettingsService.setGrant(user.user_id, granted);
            setGrants((all) => all.map((g) => (g.user_id === user.user_id ? { ...g, granted } : g)));
        } catch (e) {
            toast.error(e instanceof Error ? e.message : 'Could not change the permission');
        }
    };

    return (
        <Card className="p-6 mt-8">
            <h2 className="text-lg font-semibold text-gray-900">Technical admins</h2>
            <p className="text-sm text-gray-500 mb-4">
                These people can change the AI models, limits and engines. This is separate from HR access.
            </p>
            {error && <p className="text-sm text-red-600">{error}</p>}
            {grants.map((user) => (
                <div key={user.user_id} className="flex items-center justify-between py-2 border-t border-gray-100">
                    <div>
                        <p className="text-sm text-gray-900">{user.name || user.email}</p>
                        <p className="text-xs text-gray-500">{user.email} · {user.role}</p>
                    </div>
                    <Switch
                        checked={user.granted}
                        onCheckedChange={(value) => toggle(user, value)}
                        aria-label={`Technical admin: ${user.email}`}
                    />
                </div>
            ))}
        </Card>
    );
}
