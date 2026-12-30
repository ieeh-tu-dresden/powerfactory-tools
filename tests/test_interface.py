from __future__ import annotations

import enum
import logging
import typing as t

import pytest

from powerfactory_tools.versions.pf2022 import PowerFactoryInterface as PF2022Interface
from powerfactory_tools.versions.pf2022.types import ModeInpLoad as PF2022ModeInpLoad
from powerfactory_tools.versions.pf2022.types import PFClassId as PF2022ClassId
from powerfactory_tools.versions.pf2022.types import PowerFactoryTypes as PF2022Types
from powerfactory_tools.versions.pf2024 import PowerFactoryInterface as PF2024Interface
from powerfactory_tools.versions.pf2024.types import ModeInpLoad as PF2024ModeInpLoad
from powerfactory_tools.versions.pf2024.types import PFClassId as PF2024ClassId
from powerfactory_tools.versions.pf2024.types import PowerFactoryTypes as PF2024Types
from powerfactory_tools.versions.pf2025 import PowerFactoryInterface as PF2025Interface
from powerfactory_tools.versions.pf2025.types import ModeInpLoad as PF2025ModeInpLoad
from powerfactory_tools.versions.pf2025.types import PFClassId as PF2025ClassId
from powerfactory_tools.versions.pf2025.types import PowerFactoryTypes as PF2025Types
from powerfactory_tools.versions.pf2026 import PowerFactoryInterface
from powerfactory_tools.versions.pf2026.types import ModeInpLoad as PF2026ModeInpLoad
from powerfactory_tools.versions.pf2026.types import PFClassId as PF2026ClassId
from powerfactory_tools.versions.pf2026.types import PowerFactoryTypes as PF2026Types

PF_VERSIONS = [
    pytest.param(PF2022Interface, PF2022ClassId, PF2022Types, PF2022ModeInpLoad, id="pf2022"),
    pytest.param(PF2024Interface, PF2024ClassId, PF2024Types, PF2024ModeInpLoad, id="pf2024"),
    pytest.param(PF2025Interface, PF2025ClassId, PF2025Types, PF2025ModeInpLoad, id="pf2025"),
    pytest.param(PowerFactoryInterface, PF2026ClassId, PF2026Types, PF2026ModeInpLoad, id="pf2026"),
]


class _FakeAttrType:
    def __init__(self, name: str) -> None:
        self.name = name


class _SampleIntEnum(enum.Enum):
    ZERO = 0
    ONE = 1


class _FakeDataObject:
    def __init__(
        self,
        loc_name: str,
        class_name: str,
        attr_types: dict[str, str],
        initial_attrs: dict[str, object] | None = None,
    ) -> None:
        self.loc_name = loc_name
        self._class_name = class_name
        self._attr_types = dict(attr_types)
        self.children: list[_FakeDataObject] = []
        self.created_calls: list[tuple[str, str]] = []
        if initial_attrs is not None:
            for key, val in initial_attrs.items():
                setattr(self, key, val)

    def GetClassName(self) -> str:  # noqa: N802
        return self._class_name

    def GetAttributeType(self, name: str, /) -> _FakeAttrType:  # noqa: N802
        return _FakeAttrType(self._attr_types.get(name, "INVALID"))

    def GetContents(self, name: str = "*", recursive: bool = False, /) -> list[_FakeDataObject]:  # noqa: ARG002, FBT001, FBT002, N802
        return [child for child in self.children if f"{child.loc_name}.{child.GetClassName()}" == name]

    def CreateObject(self, class_name: str, name: str, /) -> _FakeDataObject:  # noqa: N802
        self.created_calls.append((class_name, name))
        child = _FakeDataObject(
            loc_name=name,
            class_name=class_name,
            attr_types={
                "plini": "DOUBLE",
                "mode_inp": "STRING",
                "outserv": "INTEGER",
                "typ_id": "OBJECT",
            },
            initial_attrs={"plini": 0.0, "mode_inp": "DEF", "outserv": 0, "typ_id": None},
        )
        self.children.append(child)
        return child


def _make_stub_interface(interface_cls: type[t.Any]) -> tuple[t.Any, list[int]]:
    pfi: t.Any = object.__new__(interface_cls)
    reload_calls: list[int] = []
    pfi.load_project_folders_from_pf_db = lambda: reload_calls.append(1)
    return pfi, reload_calls


class TestInterface:
    def test_init_with_project_name(self, caplog, monkeypatch):
        # Patch out module loading, app connection and project join to avoid
        # requiring the real PowerFactory binaries in CI/local dev.
        def _noop_load_powerfactory_module(*args, **kwargs) -> object:  # noqa: ARG001
            """No-op replacement that mimics loading the PowerFactory module.

            Accepts any args/kwargs to avoid linter warnings about unused
            parameters.
            """
            return object()

        monkeypatch.setattr(
            PowerFactoryInterface,
            "load_powerfactory_module_from_path",
            _noop_load_powerfactory_module,
        )

        def _noop_connect_to_app(*args, **kwargs) -> object:  # noqa: ARG001
            """No-op replacement for connecting to the PowerFactory app."""
            return object()

        monkeypatch.setattr(
            PowerFactoryInterface,
            "connect_to_app",
            _noop_connect_to_app,
        )

        def _noop_join_project(*args, **kwargs) -> None:  # noqa: ARG001
            """No-op replacement for PowerFactoryInterface.join_project used in tests.

            Accepts any positional and keyword arguments to avoid linter warnings
            about unused parameters while keeping the production interface
            unmodified.
            """
            return

        monkeypatch.setattr(
            PowerFactoryInterface,
            "join_project",
            _noop_join_project,
        )

        with caplog.at_level(logging.INFO):
            # Use the interface as a context manager so __exit__ calls close()
            project_name = "test"
            with PowerFactoryInterface(project_name=project_name):
                # nothing to do inside the context, just trigger enter/exit
                pass

            assert "Starting PowerFactory Interface ..." in caplog.text
            assert "Starting PowerFactory Interface ... Done." in caplog.text
            ## due to the no-op monkeypatching, the following commented out error logs can't be collected as AttributeError is not catched in interface.
            ## Thus we can only check that the interface attempts to start and close properly:
            # assert "Could not start PowerFactory Interface. Shut down ..." in caplog.text
            # assert "Could not activate project." in caplog.text
            # assert "Could not find PowerFactory Module." in caplog.text
            assert "Closing PowerFactory Interface ..." in caplog.text
            assert "Closing PowerFactory Interface ... Done." in caplog.text

    @pytest.mark.parametrize(("interface_cls", "pf_class_id", "pf_types", "mode_inp_load"), PF_VERSIONS)
    def test_update_value_all_attribute_types_and_validation(
        self,
        interface_cls,
        pf_class_id,
        pf_types,
        mode_inp_load,
    ):
        ref_obj = _FakeDataObject(loc_name="LoadType_1", class_name=pf_class_id.LOAD_TYPE_GENERAL.value, attr_types={})
        element = _FakeDataObject(
            loc_name="Load_1",
            class_name=pf_class_id.LOAD.value,
            attr_types={
                "outserv": pf_types.AttributeType.INTEGER.value,
                "id64": pf_types.AttributeType.INTEGER64.value,
                "plini": pf_types.AttributeType.DOUBLE.value,
                "mode_inp": pf_types.AttributeType.STRING.value,
                "typ_id": pf_types.AttributeType.OBJECT.value,
                "ivec": pf_types.AttributeType.INTEGER_VEC.value,
                "i64vec": pf_types.AttributeType.INTEGER64_VEC.value,
                "dvec": pf_types.AttributeType.DOUBLE_VEC.value,
                "dmat": pf_types.AttributeType.DOUBLE_MAT.value,
                "svec": pf_types.AttributeType.STRING_VEC.value,
                "ovec": pf_types.AttributeType.OBJECT_VEC.value,
                "unknown_type": "UNKNOWN_CUSTOM",
            },
            initial_attrs={"mode_inp": "DEF", "plini": 0.0, "outserv": 0, "typ_id": None},
        )
        pfi, _ = _make_stub_interface(interface_cls)

        # Mutates element in place, unwraps Enum, and returns element.
        returned = pfi.update_value(element, attribute="mode_inp", value=mode_inp_load.PQ)
        assert returned is element
        assert element.mode_inp == "PQ"

        # Supports keyword-only call style and all PowerFactory AttributeTypes.
        interface_cls.update_value(element=element, attribute="outserv", value=True)
        assert element.outserv is True
        pfi.update_value(element, attribute="outserv", value=_SampleIntEnum.ONE)
        assert element.outserv == 1
        expected_id64 = 42
        expected_plini_int = 2
        expected_plini_float = 3.5

        pfi.update_value(element, attribute="id64", value=expected_id64)
        assert element.id64 == expected_id64
        pfi.update_value(element, attribute="plini", value=expected_plini_int)
        assert element.plini == expected_plini_int
        pfi.update_value(element, attribute="plini", value=expected_plini_float)
        assert element.plini == expected_plini_float
        pfi.update_value(element, attribute="typ_id", value=ref_obj)
        assert element.typ_id is ref_obj
        pfi.update_value(element, attribute="typ_id", value=None)
        assert element.typ_id is None
        pfi.update_value(element, attribute="ivec", value=[0, 1, True, _SampleIntEnum.ONE])
        assert element.ivec == [0, 1, True, 1]
        pfi.update_value(element, attribute="i64vec", value=[10, 20])
        assert element.i64vec == [10, 20]
        pfi.update_value(element, attribute="dvec", value=[1, 2.5])
        assert element.dvec == [1, 2.5]
        pfi.update_value(element, attribute="dmat", value=[[1.0, 2], [3.5, 4.0]])
        assert element.dmat == [[1.0, 2], [3.5, 4.0]]
        pfi.update_value(element, attribute="svec", value=["a", mode_inp_load.PQ])
        assert element.svec == ["a", "PQ"]
        pfi.update_value(element, attribute="ovec", value=[ref_obj, None])
        assert element.ovec == [ref_obj, None]

        # Non-existent attribute raises AttributeError.
        with pytest.raises(AttributeError, match="does not exist"):
            pfi.update_value(element, attribute="nonexistent", value=1)

        # Invalid value types raise TypeError without mutating the attribute.
        invalid_cases: list[tuple[str, object]] = [
            ("outserv", 1.5),
            ("outserv", "1"),
            ("id64", "42"),
            ("plini", True),
            ("plini", mode_inp_load.PQ),
            ("mode_inp", 123),
            ("typ_id", "not-an-object"),
            ("typ_id", object()),
            ("ivec", [1, 2.5]),
            ("ivec", 1),
            ("i64vec", ["a"]),
            ("dvec", [1.0, True]),
            ("dmat", [1.0, 2.0]),
            ("dmat", [[True]]),
            ("svec", ["ok", 1]),
            ("ovec", [ref_obj, "bad"]),
            ("unknown_type", "anything"),
        ]
        for attr, bad_val in invalid_cases:
            with pytest.raises(TypeError, match="not valid for attribute"):
                pfi.update_value(element, attribute=attr, value=bad_val)

    @pytest.mark.parametrize(("interface_cls", "pf_class_id", "pf_types", "mode_inp_load"), PF_VERSIONS)
    def test_create_object_with_pfclassid_and_str_and_update_object(
        self,
        interface_cls,
        pf_class_id,
        pf_types,
        mode_inp_load,
    ):
        pfi, reload_calls = _make_stub_interface(interface_cls)
        location = _FakeDataObject(loc_name="Grid_1", class_name=pf_class_id.GRID.value, attr_types={})
        ref_type = _FakeDataObject(loc_name="Typ_1", class_name=pf_class_id.LOAD_TYPE_GENERAL.value, attr_types={})

        initial_plini = 2.5
        updated_plini = 5.0
        skipped_plini = 9.0
        expected_two = 2
        expected_three = 3
        expected_four = 4

        # Create new object using PFClassId enum directly and data including Enum + None->DataObject + unknown key.
        created = pfi.create_object(
            name="Load_A",
            class_name=pf_class_id.LOAD,
            location=location,
            data={"plini": initial_plini, "mode_inp": mode_inp_load.PQ, "typ_id": ref_type, "ignored_attr": 99},
        )
        assert created is not None
        assert location.created_calls == [(pf_class_id.LOAD.value, "Load_A")]
        assert created.plini == initial_plini
        assert created.mode_inp == "PQ"
        assert created.typ_id is ref_type
        assert not hasattr(created, "ignored_attr")
        assert len(reload_calls) == 1

        # Calling again with str class_name, force=False, update=True updates existing object in place.
        updated = pfi.create_object(
            name="Load_A",
            class_name=pf_class_id.LOAD.value,
            location=location,
            data={"plini": updated_plini},
            force=False,
            update=True,
        )
        assert updated is created
        assert created.plini == updated_plini
        assert len(location.created_calls) == 1
        assert len(reload_calls) == expected_two

        # Calling again with force=False, update=False leaves existing object unchanged and warns.
        unchanged = pfi.create_object(
            name="Load_A",
            class_name=pf_class_id.LOAD,
            location=location,
            data={"plini": skipped_plini},
            force=False,
            update=False,
        )
        assert unchanged is created
        assert created.plini == updated_plini
        assert len(reload_calls) == expected_three

        # Calling with force=True creates a second object even though one exists.
        forced = pfi.create_object(
            name="Load_A",
            class_name=pf_class_id.LOAD,
            location=location,
            force=True,
            update=False,
        )
        assert forced is not None
        assert forced is not created
        assert len(location.created_calls) == expected_two
        assert len(reload_calls) == expected_four

        # Creating a VARIABLE_MONITOR via PFClassId does NOT reload project folders.
        monitor = pfi.create_object(
            name="Mon_1",
            class_name=pf_class_id.VARIABLE_MONITOR,
            location=location,
        )
        assert monitor is not None
        assert monitor.GetClassName() == pf_class_id.VARIABLE_MONITOR.value
        assert len(reload_calls) == expected_four

        # update_object validates attribute value types via update_value.
        assert created.GetAttributeType("plini").name == pf_types.AttributeType.DOUBLE.value
        with pytest.raises(TypeError, match="not valid for attribute"):
            pfi.update_object(created, data={"plini": "invalid"})
