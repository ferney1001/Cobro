
from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import Prestamo, Pago


class PrestamoForm(forms.ModelForm):

    class Meta:
        model = Prestamo

        fields = [
            'cliente',
            'tipo_prestamo',
            'monto',
            'porcentaje_interes',
            'frecuencia',
            'numero_cuotas',
            'plazo_meses',
            'plazo_dias',
            'fecha_prestamo',
            'fecha_primer_cobro',
        ]

        widgets = {
            'cliente': forms.HiddenInput(),
            'tipo_prestamo': forms.Select(),

            'monto': forms.TextInput(
                attrs={
                    'inputmode': 'numeric',
                    'autocomplete': 'off'
                }
            ),

            'porcentaje_interes': forms.NumberInput(
                attrs={
                    'type': 'number',
                    'step': '0.01',
                    'min': '0',
                }
            ),

            'numero_cuotas': forms.NumberInput(
                attrs={
                    'type': 'number',
                    'step': '1',
                    'min': '1',
                    'inputmode': 'numeric',
                }
            ),

            'plazo_meses': forms.NumberInput(
                attrs={
                    'type': 'number',
                    'step': '1',
                    'min': '1',
                    'inputmode': 'numeric',
                }
            ),

            'plazo_dias': forms.NumberInput(
                attrs={
                    'type': 'number',
                    'step': '1',
                    'min': '1',
                    'inputmode': 'numeric',
                }
            ),

            'fecha_prestamo': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'type': 'date'}
            ),

            'fecha_primer_cobro': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'type': 'date'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['tipo_prestamo'].choices = [
            ('', 'Seleccione el tipo de préstamo'),
            ('cuotas', 'Capital + intereses en cuotas'),
            ('solo_intereses', 'Solo intereses'),
            ('factura', 'Factura'),
        ]

        self.fields['frecuencia'].choices = [
            ('', 'Seleccione la frecuencia de cobro'),
            ('diaria', 'Diaria'),
            ('semanal', 'Semanal'),
            ('quincenal', 'Cada 15 días'),
            ('mensual', 'Mensual'),
        ]

        self.fields['plazo_meses'].required = False
        self.fields['plazo_dias'].required = False

        if not self.instance.pk:
            self.initial['fecha_prestamo'] = timezone.localdate()
            self.initial['plazo_meses'] = None


    def clean(self):

        cleaned_data = super().clean()

        tipo_prestamo = cleaned_data.get('tipo_prestamo')
        plazo_dias = cleaned_data.get('plazo_dias')
        plazo_meses = cleaned_data.get('plazo_meses')

        if tipo_prestamo == 'factura':

            if not plazo_dias or plazo_dias <= 0:
                self.add_error(
                    'plazo_dias',
                    'Ingresa una cantidad de días válida.'
                )
            else:
                # Factura utiliza los días para calcular los intereses.
                # No modifica la frecuencia ni el número de cuotas.
                cleaned_data['plazo_meses'] = 1

        else:

            if not plazo_meses or plazo_meses <= 0:
                self.add_error(
                    'plazo_meses',
                    'Ingresa un plazo en meses válido.'
                )

        return cleaned_data


class PrestamoEditarForm(forms.ModelForm):

    class Meta:
        model = Prestamo

        fields = [
            'tipo_prestamo',
            'monto',
            'porcentaje_interes',
            'frecuencia',
            'numero_cuotas',
            'plazo_meses',
            'plazo_dias',
            'fecha_prestamo',
            'fecha_primer_cobro',
        ]

        widgets = {
            'tipo_prestamo': forms.Select(),

            'monto': forms.NumberInput(
                attrs={
                    'type': 'number',
                    'step': '1',
                    'min': '1',
                    'inputmode': 'numeric',
                }
            ),

            'porcentaje_interes': forms.NumberInput(
                attrs={
                    'type': 'number',
                    'step': '0.01',
                    'min': '0',
                }
            ),

            'numero_cuotas': forms.NumberInput(
                attrs={
                    'type': 'number',
                    'step': '1',
                    'min': '1',
                    'inputmode': 'numeric',
                }
            ),

            'plazo_meses': forms.NumberInput(
                attrs={
                    'type': 'number',
                    'step': '1',
                    'min': '1',
                    'inputmode': 'numeric',
                }
            ),

            'plazo_dias': forms.NumberInput(
                attrs={
                    'type': 'number',
                    'step': '1',
                    'min': '1',
                    'inputmode': 'numeric',
                }
            ),

            'fecha_prestamo': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'type': 'date'}
            ),

            'fecha_primer_cobro': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'type': 'date'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['tipo_prestamo'].choices = [
            ('', 'Seleccione el tipo de préstamo'),
            ('cuotas', 'Capital + intereses en cuotas'),
            ('solo_intereses', 'Solo intereses'),
            ('factura', 'Factura'),
        ]

        self.fields['frecuencia'].choices = [
            ('', 'Seleccione la frecuencia de cobro'),
            ('diaria', 'Diaria'),
            ('semanal', 'Semanal'),
            ('quincenal', 'Cada 15 días'),
            ('mensual', 'Mensual'),
        ]

        self.fields['plazo_meses'].required = False
        self.fields['plazo_dias'].required = False

    def clean(self):

        cleaned_data = super().clean()

        tipo_prestamo = cleaned_data.get('tipo_prestamo')
        plazo_dias = cleaned_data.get('plazo_dias')

        if tipo_prestamo == 'factura':

            if not plazo_dias or plazo_dias <= 0:
                self.add_error(
                    'plazo_dias',
                    'Ingresa una cantidad de días válida.'
                )
            else:
                cleaned_data['numero_cuotas'] = plazo_dias
                cleaned_data['frecuencia'] = 'diaria'
                cleaned_data['plazo_meses'] = 1

        return cleaned_data


class PagoForm(forms.ModelForm):

    class Meta:
        model = Pago

        fields = [
            'monto',
            'fecha_hora',
            'medio_pago'
        ]

        widgets = {
            'monto': forms.TextInput(
                attrs={
                    'inputmode': 'numeric',
                    'autocomplete': 'off'
                }
            ),

            'fecha_hora': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={'type': 'datetime-local'}
            ),

            'medio_pago': forms.Select(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if not self.instance.pk:
            self.initial['fecha_hora'] = timezone.localtime().strftime(
                '%Y-%m-%dT%H:%M'
            )

        self.fields['medio_pago'].choices = [
            ('', 'Seleccione el medio de pago'),
            ('efectivo', '💵 Efectivo'),
            ('nequi', '📱 Nequi'),
        ]

        self.fields['medio_pago'].required = True

    def clean_monto(self):

        valor = self.cleaned_data['monto']

        if isinstance(valor, str):
            valor = valor.replace('.', '').replace(',', '').strip()

            if valor == '':
                raise forms.ValidationError(
                    'Ingresa un monto.'
                )

            try:
                monto = Decimal(valor)
            except Exception:
                raise forms.ValidationError(
                    'Ingresa un monto válido.'
                )
        else:
            monto = valor

        if monto <= 0:
            raise forms.ValidationError(
                'El monto debe ser mayor que cero.'
            )

        if monto != monto.quantize(Decimal('1')):
            raise forms.ValidationError(
                'El pago debe registrarse en pesos enteros, sin centavos.'
            )

        return monto

class CuotaExtraordinariaForm(forms.Form):

    valor = forms.DecimalField(
        label='Valor de la cuota extraordinaria',
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('1.00'),
        widget=forms.NumberInput(
            attrs={
                'type': 'number',
                'step': '1',
                'min': '1',
                'inputmode': 'numeric',
                'placeholder': 'Ingrese el valor de los intereses'
            }
        ),
        help_text='Ingresa el valor que se cobrará por mora.'
    )