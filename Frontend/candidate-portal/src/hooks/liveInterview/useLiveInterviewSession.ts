import { useQuery } from '@tanstack/react-query'
import { queryKeys } from '../../lib/queryKeys'
import { api } from '../../services/api'

export function useLiveInterviewSessionToken() {
    return useQuery({
        queryKey: queryKeys.liveInterview.sessionToken(),
        queryFn: () => api.liveInterview.getSessionToken(),
        staleTime: 0,
        gcTime: 0,
    })
}
