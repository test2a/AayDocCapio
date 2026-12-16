"""Synthetic fixtures for the Computation of Income tests (F-147).

Every identifier is an approved placeholder and every amount is invented.
"""

from __future__ import annotations

PAN = "AABCP1234F"
TAN_SALARY = "ABCD12345E"
TAN_OTHER = "AMRA12345D"
NAME = "Sample Client"


def itr1_data() -> dict:
    """ITR-1, AY 2025-26, new regime. Total income 9,67,600, tax 48,630."""
    return {
        "ITR": {
            "ITR1": {
                "CreationInfo": {"SWVersionNo": "1.0"},
                "Form_ITR1": {
                    "FormName": "ITR-1", "Description": "Sahaj",
                    "AssessmentYear": "2025", "SchemaVer": "Ver1.0",
                    "FormVer": "Ver1.0",
                },
                "PersonalInfo": {
                    "AssesseeName": {"FirstName": "Sample", "SurNameOrOrgName": "Client"},
                    "PAN": PAN,
                },
                "FilingStatus": {"ReturnFileSec": 11, "OptOutNewTaxRegime": "N"},
                "ITR1_IncomeDeductions": {
                    "GrossSalary": 1200000,
                    "Salary": 1150000,
                    "PerquisitesValue": 50000,
                    "AllwncExemptUs10": {"TotalAllwncExemptUs10": 50000},
                    "NetSalary": 1150000,
                    "DeductionUs16": 50000,
                    "DeductionUs16ia": 50000,
                    "EntertainmentAlw16ii": 0,
                    "ProfessionalTaxUs16iii": 2400,
                    "IncomeFromSal": 1097600,
                    "PropertyDetails": [],
                    "TotalIncomeChargeableUnHP": 0,
                    "IncomeOthSrc": 30000,
                    "OthersInc": {"OthersIncDtlsOthSrc": [{
                        "OthSrcNatureDesc": "SAV",
                        "OthSrcOthNatOfInc": "Savings bank interest",
                        "OthSrcOthAmount": 30000,
                    }]},
                    "GrossTotIncome": 1127600,
                    "DeductUndChapVIA": {
                        "Section80C": 150000,
                        "Section80TTA": 10000,
                        "TotalChapVIADeductions": 160000,
                    },
                    "TotalIncome": 967600,
                },
                "ITR1_TaxComputation": {
                    "TotalTaxPayable": 46760,
                    "Rebate87A": 0,
                    "TaxPayableOnRebate": 46760,
                    "EducationCess": 1870,
                    "GrossTaxLiability": 48630,
                    "Section89": 0,
                    "NetTaxLiability": 48630,
                    "TotalIntrstPay": 0,
                    "IntrstPay": {},
                    "TotTaxPlusIntrstPay": 48630,
                },
                "TaxPaid": {
                    "TaxesPaid": {
                        "AdvanceTax": 0, "TDS": 94000, "TCS": 10000,
                        "SelfAssessmentTax": 0, "TotalTaxesPaid": 104000,
                    },
                    "BalTaxPayable": 0,
                },
                "Refund": {"RefundDue": 55370},
                "TDSonSalaries": {
                    "TDSonSalary": [{
                        "EmployerOrDeductorOrCollectDetl": {
                            "TAN": TAN_SALARY,
                            "EmployerOrDeductorOrCollecterName": "Sample Pvt Ltd",
                        },
                        "IncChrgSal": 1150000,
                        "TotalTDSSal": 90000,
                    }],
                    "TotalTDSonSalaries": 90000,
                },
                "TDSonOthThanSals": {
                    "TDSonOthThanSal": [{
                        "EmployerOrDeductorOrCollectDetl": {
                            "TAN": TAN_OTHER,
                            "EmployerOrDeductorOrCollecterName": "Sample Finance",
                        },
                        "TDSSection": "94A",
                        "AmtForTaxDeduct": 100000,
                        "DeductedYr": 2025,
                        "TotTDSOnAmtPaid": 4000,
                        "ClaimOutOfTotTDSOnAmtPaid": 4000,
                    }],
                    "TotalTDSonOthThanSals": 4000,
                },
                "ScheduleTDS3Dtls": {"TDS3Details": [], "TotalTDS3Details": 0},
                "ScheduleTCS": {
                    "TCS": [{
                        "EmployerOrDeductorOrCollectDetl": {
                            "TAN": TAN_OTHER,
                            "EmployerOrDeductorOrCollecterName": "Sample Motors",
                        },
                        "AmtTaxCollected": 1000000,
                        "CollectedYr": 2025,
                        "TotalTCS": 10000,
                        "AmtTCSClaimedThisYear": 10000,
                    }],
                    "TotalSchTCS": 10000,
                },
                "TaxPayments": {"TaxPayment": [], "TotalTaxPayments": 0},
                "LTCG112A": {"TotSaleCnsdrn": 0, "TotCstAcqisn": 0, "LongCap112A": 0},
                "Verification": {},
            }
        }
    }


def itr2_data() -> dict:
    """ITR-2, AY 2026-27, new regime. Total income 16,72,600, tax 1,39,901."""
    return {
        "ITR": {
            "ITR2": {
                "CreationInfo": {"SWVersionNo": "1.0"},
                "Form_ITR2": {
                    "FormName": "ITR-2", "AssessmentYear": "2026",
                    "SchemaVer": "Ver1.0", "FormVer": "Ver1.0",
                },
                "PartA_GEN1": {
                    "PersonalInfo": {
                        "AssesseeName": {"FirstName": "Sample", "SurNameOrOrgName": "Client"},
                        "PAN": PAN,
                    },
                    "FilingStatus": {
                        "ReturnFileSec": 11, "OptOutNewTaxRegime": "N",
                        "ResidentialStatus": "RES",
                    },
                },
                "ScheduleS": {
                    "TotalGrossSalary": 1800000,
                    "AllwncExtentExemptUs10": 0,
                    "NetSalary": 1800000,
                    "DeductionUnderSection16ia": 75000,
                    "EntertainmntalwncUs16ii": 0,
                    "ProfessionalTaxUs16iii": 2400,
                    "TotIncUnderHeadSalaries": 1722600,
                },
                "ScheduleHP": {"PropertyDetails": [], "TotalIncomeChargeableUnHP": 0},
                "ScheduleVIA": {
                    "DeductUndChapVIA": {
                        "Section80C": 150000,
                        "Section80CCD1B": 50000,
                        "TotalChapVIADeductions": 200000,
                    }
                },
                "PartB-TI": {
                    "Salaries": 1722600,
                    "IncomeFromHP": 0,
                    "CapGain": {
                        "ShortTerm": {"TotalShortTerm": 0},
                        "LongTerm": {"TotalLongTerm": 100000},
                        "ShortTermLongTermTotal": 100000,
                        "CapGains30Per115BBH": 0,
                        "TotalCapGains": 100000,
                    },
                    "IncFromOS": {
                        "OtherSrcThanOwnRaceHorse": 50000,
                        "IncChargblSplRate": 0,
                        "FromOwnRaceHorse": 0,
                        "TotIncFromOS": 50000,
                    },
                    "GrossTotalIncome": 1872600,
                    "DeductionsUnderScheduleVIA": 200000,
                    "TotalIncome": 1672600,
                },
                "PartB_TTI": {
                    "ComputationOfTaxLiability": {
                        "TaxPayableOnTI": 134520,
                        "Rebate87A": 0,
                        "TaxPayableOnRebate": 134520,
                        "TotalSurcharge": 0,
                        "EducationCess": 5381,
                        "GrossTaxLiability": 139901,
                        "TaxRelief": 0,
                        "NetTaxLiability": 139901,
                        "IntrstPay": {
                            "IntrstPayUs234A": 0, "IntrstPayUs234B": 0,
                            "IntrstPayUs234C": 0, "LateFilingFee234F": 0,
                            "TotalIntrstPay": 0, "FeeFurnish234I": 0,
                        },
                        "AggregateTaxInterestLiability": 139901,
                    },
                    "TaxPaid": {
                        "TaxesPaid": {
                            "AdvanceTax": 10000, "TDS": 120000, "TCS": 0,
                            "SelfAssessmentTax": 9901, "TotalTaxesPaid": 139901,
                        },
                        "BalTaxPayable": 0,
                    },
                    "Refund": {"RefundDue": 0},
                },
                "ScheduleIT": {
                    "TaxPayment": [{
                        "BSRCode": "0000123", "DateDep": "2026-03-15",
                        "SrlNoOfChaln": 1, "Amt": 10000,
                    }],
                    "TotalTaxPayments": 10000,
                },
                "ScheduleTDS1": {
                    "TDSonSalary": [{
                        "EmployerOrDeductorOrCollectDetl": {
                            "TAN": TAN_SALARY,
                            "EmployerOrDeductorOrCollecterName": "Sample Pvt Ltd",
                        },
                        "IncChrgSal": 1800000,
                        "TotalTDSSal": 120000,
                    }],
                    "TotalTDSonSalaries": 120000,
                },
                "ScheduleTDS2": {"TDSOthThanSalaryDtls": [], "TotalTDSonOthThanSals": 0},
                "ScheduleTDS3": {"TDS3onOthThanSalDtls": [], "TotalTDS3OnOthThanSal": 0},
                "ScheduleTCS": {"TCS": [], "TotalSchTCS": 0},
                "Verification": {},
            }
        }
    }


def itr4_data() -> dict:
    """ITR-4, AY 2024-25, new regime, 44ADA. Total income 8,20,000, tax 38,480."""
    return {
        "ITR": {
            "ITR4": {
                "CreationInfo": {"SWVersionNo": "1.0"},
                "Form_ITR4": {
                    "FormName": "ITR-4", "AssessmentYear": "2024",
                    "SchemaVer": "Ver1.0", "FormVer": "Ver1.0",
                },
                "PersonalInfo": {
                    "AssesseeName": {"FirstName": "Sample", "SurNameOrOrgName": "Client"},
                    "PAN": PAN,
                },
                "FilingStatus": {"ReturnFileSec": 11, "OptOutNewTaxRegime": "N"},
                "IncomeDeductions": {
                    "IncomeFromBusinessProf": 800000,
                    "GrossSalary": 0, "NetSalary": 0, "IncomeFromSal": 0,
                    "PropertyDetails": [], "TotalIncomeChargeableUnHP": 0,
                    "IncomeOthSrc": 20000,
                    "OthersInc": {"OthersIncDtlsOthSrc": [{
                        "OthSrcNatureDesc": "IFD",
                        "OthSrcOthNatOfInc": "Interest on deposits",
                        "OthSrcOthAmount": 20000,
                    }]},
                    "GrossTotIncome": 820000,
                    "DeductUndChapVIA": {"TotalChapVIADeductions": 0},
                    "TotalIncome": 820000,
                },
                "TaxComputation": {
                    "TotalTaxPayable": 37000,
                    "Rebate87A": 0,
                    "TaxPayableOnRebate": 37000,
                    "EducationCess": 1480,
                    "GrossTaxLiability": 38480,
                    "Section89": 0,
                    "NetTaxLiability": 38480,
                    "IntrstPay": {},
                    "TotTaxPlusIntrstPay": 38480,
                },
                "TaxPaid": {
                    "TaxesPaid": {
                        "AdvanceTax": 10000, "TDS": 0, "TCS": 0,
                        "SelfAssessmentTax": 28480, "TotalTaxesPaid": 38480,
                    },
                    "BalTaxPayable": 0,
                },
                "Refund": {"RefundDue": 0},
                "ScheduleBP": {
                    "PersumptiveInc44AD": {},
                    "PersumptiveInc44ADA": {
                        "GrsReceipt": 1600000,
                        "TotPersumptiveInc44ADA": 800000,
                    },
                    "PersumptiveInc44AE": {},
                },
                "ScheduleIT": {
                    "TaxPayment": [{
                        "BSRCode": "0000123", "DateDep": "2025-03-15",
                        "SrlNoOfChaln": 1, "Amt": 10000,
                    }],
                    "TotalTaxPayments": 10000,
                },
                "TDSonSalaries": {"TDSonSalary": [], "TotalTDSonSalaries": 0},
                "TDSonOthThanSals": {"TDSonOthThanSalDtls": [], "TotalTDSonOthThanSals": 0},
                "ScheduleTDS3Dtls": {"TDS3Details": [], "TotalTDS3Details": 0},
                "ScheduleTCS": {"TCS": [], "TotalSchTCS": 0},
                "LTCG112A": {"TotSaleCnsdrn": 0, "TotCstAcqisn": 0, "LongCap112A": 0},
                "Verification": {},
            }
        }
    }


def form_26as_txt() -> str:
    """Synthetic Form 26AS TXT with salary TDS, other TDS and TCS."""
    lines = [
        "Annual Tax Statement",
        "Permanent Account Number (PAN)^Name of Assessee^Financial Year^Assessment Year",
        f"{PAN}^{NAME}^2024-25^2025-26",
        "^PART-I – Details of Tax Deducted at Source",
        "Sr. No.^Name of Deductor^TAN of Deductor^Total Amount Paid / Credited(Rs.)^Total Tax Deducted(Rs.)^Total TDS Deposited(Rs.)",
        "^Sr. No.^Section^Transaction Date^Amount Paid / Credited(Rs.)^Tax Deducted(Rs.)^TDS Deposited(Rs.)",
        f"1^Sample Pvt Ltd^{TAN_SALARY}^1150000^90000^90000",
        "^1.1^192^01-Jun-2024^1150000^90000^90000",
        f"2^Sample Finance^{TAN_OTHER}^100000^5000^5000",
        "^2.1^194A^15-Jul-2024^100000^5000^5000",
        "^PART-VI – Details of Tax Collected at Source",
        "Sr. No.^Name of Collector^TAN of Collector^Total Amount Paid / Debited(Rs.)^Total Tax Collected(Rs.)^Total TCS Deposited(Rs.)",
        "^Sr. No.^Section^Transaction Date^Amount Paid / Debited(Rs.)^Tax Collected(Rs.)^TCS Deposited(Rs.)",
        f"1^Sample Motors^{TAN_OTHER}^1000000^10000^10000",
        "^1.1^206C(1H)^05-Jul-2024^1000000^10000^10000",
    ]
    return "\n".join(lines) + "\n"


def ais_decrypted_data() -> dict:
    """Synthetic decrypted AIS JSON with one TDS info code and one SFT code."""
    return {
        "metadata": {"loggedInPan": PAN, "downloadDate": "01-Aug-2025"},
        "header": {
            "columnLabel": ["Financial Year", "PAN"],
            "columnData": ["2024-25", PAN],
        },
        "partA": {
            "columnLabel": ["PAN", "Name of Assessee"],
            "columnData": [PAN, NAME],
        },
        "partB": {
            "sections": [
                {
                    "sectionKey": "tdsTcs",
                    "elements": [
                        {
                            "l2": {
                                "columnData": [[
                                    "TDS", "TDS-192", "TDS on salary",
                                    f"Sample Pvt Ltd ({TAN_SALARY})", 12, "90000",
                                ]]
                            },
                            "l1": {
                                "columnLabel": [
                                    {"name": "TAN"}, {"name": "Info Code"},
                                    {"name": "TDS Deducted"},
                                ],
                                "columnData": [[TAN_SALARY, "TDS-192", "90000"]],
                            },
                        }
                    ],
                },
                {
                    "sectionKey": "sft",
                    "elements": [
                        {
                            "l2": {
                                "columnData": [[
                                    "SFT", "SFT-016", "Interest income - savings bank",
                                    "Sample Bank", 1, "30000",
                                ]]
                            },
                            "l1": {
                                "columnLabel": [{"name": "Amount"}],
                                "columnData": [["30000"]],
                            },
                        }
                    ],
                },
            ]
        },
    }
