import { createContext, useContext } from 'react'

import type { ApiConfig } from './api'

export const ConfigContext = createContext<ApiConfig | undefined>(undefined)
export const useApiConfig = () => useContext(ConfigContext)
