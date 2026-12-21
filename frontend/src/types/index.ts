export interface User {
  id: string
  email: string
  user_metadata?: {
    full_name?: string
    username?: string
    dob?: string
  }
}

export type Gender = 'Male' | 'Female'
export type SmokingStatus = 'Never' | 'Former' | 'Current'
export type GeneticRisk = 'Low' | 'Medium' | 'High'

export interface ScreeningInput {
  age: number
  gender: Gender
  bmi: number
  alcohol_consumption: number
  smoking: SmokingStatus
  genetic_risk: GeneticRisk
  physical_activity: number
  diabetes: boolean
  hypertension: boolean
  liver_function_test: number
}

export interface ScreeningResult {
  record_id?: string
  result_label: string
  risk_class: number
  model_version: string
  model_available: boolean
  screened_at: string
  input_summary: Record<string, any>
  disclaimer: string
}

export interface WhatIfResult {
  baseline: ScreeningResult
  scenario: ScreeningResult
  changed_fields: string[]
}

export type ValidationStatus =
  | 'Valid Medical File'
  | 'Unsupported File Format'
  | 'Invalid or Corrupted File'
  | 'Medical Content Not Recognized'
  | 'Manual Verification Required'

export interface FileUploadResponse {
  file_id?: string
  file_name: string
  file_size: number
  file_type: string
  validation_status: ValidationStatus
  validation_message: string
  uploaded: boolean
}

export interface Profile {
  id: string
  email: string
  username?: string | null
  full_name?: string | null
  date_of_birth?: string | null
  created_at?: string | null
  updated_at?: string | null
}
