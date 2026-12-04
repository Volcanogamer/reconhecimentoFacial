from django import forms
from .models import (
    Usuario,
    ColetaFaces,
    RegistroPonto,
    ExperimentoFacial,
    TentativaExperimento,
)


class UsuarioForm(forms.ModelForm):
    class Meta:
        model = Usuario
        fields = ["foto_facial", "nome", "cpf"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


# Suporta Multiplos Arquivos
class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_file_clean = super().clean
        if isinstance(data, (list, tuple)):
            result = [single_file_clean(d, initial) for d in data]
        else:
            result = [single_file_clean(data, initial)]
        return result


class ColetaFacesForm(forms.ModelForm):
    images = MultipleFileField()

    class Meta:
        model = ColetaFaces
        fields = ["images"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class ExperimentoFacialForm(forms.ModelForm):
    class Meta:
        model = ExperimentoFacial
        fields = ["nome"]
        labels = {"nome": "Nome do experimento"}
        widgets = {
            "nome": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ex.: Avaliação de reconhecimento facial – TCC",
                }
            ),
        }


class TentativaExperimentoForm(forms.ModelForm):
    class Meta:
        model = TentativaExperimento
        fields = [
            "participante_esperado",
            "participante_desconhecido",
            "condicao",
        ]
        labels = {
            "participante_esperado": "Participante cadastrado",
            "participante_desconhecido": "Pessoa não cadastrada",
            "condicao": "Condição experimental",
        }
        widgets = {
            "participante_esperado": forms.Select(attrs={"class": "form-select"}),
            "participante_desconhecido": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
            "condicao": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["participante_esperado"].queryset = Usuario.objects.order_by("nome")
        self.fields["participante_esperado"].required = False
        self.fields["participante_desconhecido"].required = False

    def clean(self):
        cleaned_data = super().clean()
        participante = cleaned_data.get("participante_esperado")
        desconhecido = cleaned_data.get("participante_desconhecido", False)

        if desconhecido and participante:
            raise forms.ValidationError(
                "Selecione um usuário cadastrado ou marque pessoa não cadastrada, não ambos."
            )

        if not desconhecido and not participante:
            self.add_error(
                "participante_esperado",
                "Selecione um participante cadastrado ou marque pessoa não cadastrada.",
            )

        return cleaned_data


"""
class RegistroPontoForm(forms.ModelForm):
    class Meta:
        model = RegistroPonto
        fields = ['usuario', 'hora', 'tipo']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
"""
